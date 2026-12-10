"""Shared plugin lifecycle scripts and boot loop, run in a disposable filesystem namespace."""
import io
import gzip
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import time
import unittest
from sr7410.boot import HOOK, PLUGIN_LOOP_MARKER

ROOT = Path(__file__).resolve().parents[1]
LIFECYCLE = ("install.sh", "start.sh", "stop.sh", "uninstall.sh", "autostart.sh")


def bundle(monitor: bytes) -> bytes:
    raw = io.BytesIO()
    with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as archive:
            info = tarfile.TarInfo("dlspeed_rt/dlspeed_monitor.sh")
            info.size = len(monitor)
            archive.addfile(info, io.BytesIO(monitor))
    return raw.getvalue()


class PluginShellTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="plugin-shell-")
        self.root = Path(self.temporary.name)
        self.plugin_root = self.root / "Plugin"
        self.ssh = self.plugin_root / "sr7410-ssh"
        self.override = self.plugin_root / "apps/dlspeed_rt.tar.gz"
        for directory in (self.ssh, self.override.parent, self.root / "etc", self.root / "var"):
            directory.mkdir(parents=True)
        (self.ssh / "autostart.enabled").touch()
        self.owned = bundle(b"#!/bin/sh\n# old hook\n")
        (self.ssh / "boot-created.tar.gz").write_bytes(self.owned)
        self.override.write_bytes(self.owned)
        (self.root / "etc/dlspeed_rt.tar.gz").write_bytes(b"stock")
        tools = self.root / "tools"
        tools.mkdir()
        for name, body in (("id", "printf '0\\n'"), ("uname", "printf 'aarch64\\n'"),
                           ("df", "printf 'Filesystem 1K Used Available\\nflash 1 1 99999\\n'")):
            (tools / name).write_text("#!/bin/sh\n" + body + "\n")
            (tools / name).chmod(0o755)
        self.environment = dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"])

    def tearDown(self):
        self.temporary.cleanup()

    def redirect(self, text):
        return re.sub(r"(?<![A-Za-z0-9_/.])/(?:Plugin|var|etc|home|proc)\b",
                      lambda match: str(self.root) + match.group(), text)

    def lifecycle(self, directory, *names):
        directory.mkdir(parents=True, exist_ok=True)
        for name in names or LIFECYCLE:
            (directory / name).write_text(self.redirect((ROOT / "router/common" / name).read_text()))

    def run_sh(self, script, *args, cwd=None):
        return subprocess.run(["sh", str(script), *args], capture_output=True, text=True,
                              env=self.environment, cwd=cwd)

    def stage(self, override: bytes):
        stage = self.root / "var/sr7410-demo-setup-test"
        stage.mkdir()
        for name, data in (("stock.tar.gz", b"stock"), ("previous.tar.gz", self.owned),
                           ("override.tar.gz", override)):
            (stage / name).write_bytes(data)
        return stage

    def test_boot_loop_starts_each_flagged_plugin_once(self):
        starters = {}
        for name in ("ssh", "alpha", "beta", "Bad"):
            directory = self.plugin_root / ("sr7410-" + name)
            directory.mkdir(exist_ok=True)
            (directory / "start.sh").write_text("#!/bin/sh\necho x >> " + str(directory / "started") + "\n")
            (directory / "start.sh").chmod(0o755)
            starters[name] = directory / "started"
        for name in ("alpha", "Bad"):
            (self.plugin_root / ("sr7410-" + name) / "autostart.enabled").touch()
        hook = self.root / "hook.sh"
        hook.write_text(self.redirect(HOOK.decode()))
        subprocess.run(["sh", str(hook)], check=True, env=self.environment)
        deadline = time.time() + 3
        while time.time() < deadline and not (starters["ssh"].exists() and starters["alpha"].exists()):
            time.sleep(0.02)
        time.sleep(0.1)
        self.assertEqual(starters["ssh"].read_text(), "x\n")
        self.assertEqual(starters["alpha"].read_text(), "x\n")
        self.assertFalse(starters["beta"].exists())
        self.assertFalse(starters["Bad"].exists())

    def test_autostart_refreshes_old_hook_and_skips_identical(self):
        base = self.plugin_root / "sr7410-demo"
        self.lifecycle(base, "autostart.sh")
        (base / "VERSION").write_text("v\n")
        # The status check looks for the loop line, which the fixture also redirects.
        current = bundle(self.redirect(HOOK.decode()).encode() + b"stock\n")
        stage = self.stage(current)
        result = self.run_sh(base / "autostart.sh", "enable", str(stage))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.override.read_bytes(), current)
        self.assertEqual((self.ssh / "boot-created.tar.gz").read_bytes(), current)
        self.assertIn("enabled", self.run_sh(base / "autostart.sh", "status").stdout)
        self.assertIn(PLUGIN_LOOP_MARKER, HOOK)
        os.utime(self.override, (1, 1))
        (stage / "previous.tar.gz").write_bytes(current)
        self.assertEqual(self.run_sh(base / "autostart.sh", "enable", str(stage)).returncode, 0)
        self.assertEqual(self.override.stat().st_mtime, 1)
        self.assertEqual(self.run_sh(base / "autostart.sh", "disable").returncode, 0)
        self.assertFalse((base / "autostart.enabled").exists())
        self.assertTrue((self.ssh / "autostart.enabled").exists())

    def test_autostart_never_replaces_unowned_bundle(self):
        base = self.plugin_root / "sr7410-demo"
        self.lifecycle(base, "autostart.sh")
        (base / "VERSION").write_text("v\n")
        self.override.write_bytes(b"other software")
        stage = self.stage(bundle(HOOK))
        self.assertNotEqual(self.run_sh(base / "autostart.sh", "enable", str(stage)).returncode, 0)
        self.assertEqual(self.override.read_bytes(), b"other software")
        self.assertFalse((base / "autostart.enabled").exists())

    def package(self, version):
        package = self.root / ("package-" + version)
        self.lifecycle(package)
        (package / "plugin.conf").write_text('NAME=demo\nKEEP="data.db"\n')
        (package / "VERSION").write_text(version + "\n")
        (package / "program").write_text(version)
        return package

    def test_install_then_upgrade_keeps_user_data_and_flag(self):
        base = self.plugin_root / "sr7410-demo"
        result = self.run_sh("install.sh", cwd=self.package("v1"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((base / "program").read_text(), "v1")
        (base / "data.db").write_text("saved")
        (base / "autostart.enabled").touch()
        (base / "scratch").write_text("old file")
        (base / "stop.sh").write_text("touch " + str(self.root / "old-stopped") + "\n")
        result = self.run_sh("install.sh", cwd=self.package("v2"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("upgraded", result.stdout)
        self.assertTrue((self.root / "old-stopped").exists())
        self.assertEqual((base / "program").read_text(), "v2")
        self.assertEqual((base / "data.db").read_text(), "saved")
        self.assertTrue((base / "autostart.enabled").exists())
        self.assertFalse((base / "scratch").exists())
        self.assertFalse(Path(str(base) + ".old").exists())

    def test_page_plugin_requires_web_layer(self):
        package = self.package("v1")
        (package / "web").mkdir()
        (package / "web/page.js").write_text("page")
        self.assertNotEqual(self.run_sh("install.sh", cwd=package).returncode, 0)
        self.assertFalse((self.plugin_root / "sr7410-demo").exists())

    def test_uninstall_removes_web_layer_with_last_page_only(self):
        web = self.plugin_root / "sr7410-web"
        web.mkdir()
        (web / "VERSION").write_text("w\n")
        (web / "refresh.sh").write_text("true\n")
        (web / "stop.sh").write_text("true\n")
        (web / "uninstall.sh").write_text(self.redirect((ROOT / "router/web/uninstall.sh").read_text()))
        for name in ("one", "two"):
            base = self.plugin_root / ("sr7410-" + name)
            self.lifecycle(base)
            (base / "VERSION").write_text("v\n")
            (base / "web").mkdir()
            (base / "web/page.js").write_text("page")
        result = self.run_sh(self.plugin_root / "sr7410-one/uninstall.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.plugin_root / "sr7410-one").exists())
        self.assertTrue(web.exists())
        self.assertEqual(self.run_sh(self.plugin_root / "sr7410-two/uninstall.sh").returncode, 0)
        self.assertFalse(web.exists())
        self.assertTrue((self.ssh / "autostart.enabled").exists())
        self.assertEqual(self.override.read_bytes(), self.owned)


if __name__ == "__main__":
    unittest.main()
