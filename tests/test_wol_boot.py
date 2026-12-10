"""WOL boot entry and uninstall must never touch SSH, Larktun or shared runtime files."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import unittest
from sr7410.boot import HOOK

ROOT = Path(__file__).resolve().parents[1]


class WolBootTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="sr7410-wol-boot-")
        self.root = Path(self.temporary.name)
        self.ssh = self.root / "Plugin/sr7410-ssh"
        self.lark = self.root / "Plugin/sr7410-larktun"
        self.wol = self.root / "Plugin/sr7410-wol"
        self.override = self.root / "Plugin/apps/dlspeed_rt.tar.gz"
        for directory in (self.ssh / "lib", self.lark, self.wol, self.override.parent,
                          self.root / "etc", self.root / "var"):
            directory.mkdir(parents=True, exist_ok=True)
        (self.ssh / "lib/libc.so.6").write_bytes(b"shared libc")
        (self.ssh / "autostart.enabled").touch()
        (self.lark / "autostart.enabled").touch()
        (self.lark / "larktund.state").write_bytes(b"node state")
        (self.root / "var/zsl").symlink_to(self.ssh / "lib")
        (self.ssh / "boot-created.tar.gz").write_bytes(b"owned SSH component")
        self.override.write_bytes(b"owned SSH component")
        (self.root / "etc/dlspeed_rt.tar.gz").write_bytes(b"stock")
        self.stage = self.root / "var/sr7410-wol-setup-test"
        self.stage.mkdir()
        for name, data in (("stock.tar.gz", b"stock"), ("previous.tar.gz", b"owned SSH component"),
                           ("override.tar.gz", b"new shared component")):
            (self.stage / name).write_bytes(data)
        (self.wol / "VERSION").write_text("synthetic\n")
        (self.wol / "hosts.db").write_text("saved\n")
        for name in ("autostart.sh", "stop.sh", "uninstall.sh"):
            script = self.wol / name
            script.write_text(self.redirect((ROOT / "router/wol" / name).read_text()))
            script.chmod(0o755)
        tools = self.root / "tools"
        tools.mkdir()
        (tools / "id").write_text("#!/bin/sh\nprintf '0\\n'\n")
        (tools / "id").chmod(0o755)
        self.environment = dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"])

    def redirect(self, text):
        return re.sub(r"(?<![A-Za-z0-9_/])/(?:Plugin|var|etc|apps|home)\b",
                      lambda match: str(self.root) + match.group(), text)

    def tearDown(self):
        self.temporary.cleanup()

    def run_script(self, name, *args):
        return subprocess.run(["sh", str(self.wol / name), *args],
                              capture_output=True, env=self.environment)

    def assert_other_tools_intact(self):
        self.assertTrue((self.ssh / "autostart.enabled").exists())
        self.assertTrue((self.lark / "autostart.enabled").exists())
        self.assertEqual((self.ssh / "lib/libc.so.6").read_bytes(), b"shared libc")
        self.assertEqual((self.lark / "larktund.state").read_bytes(), b"node state")
        self.assertEqual(os.readlink(self.root / "var/zsl"), str(self.ssh / "lib"))
        self.assertEqual((self.ssh / "boot-created.tar.gz").read_bytes(), self.override.read_bytes())

    def test_enable_disable_only_touch_wol_flag(self):
        result = self.run_script("autostart.sh", "enable", str(self.stage))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.override.read_bytes(), b"new shared component")
        self.assertTrue((self.wol / "autostart.enabled").exists())
        self.assertEqual(self.run_script("autostart.sh", "disable").returncode, 0)
        self.assertFalse((self.wol / "autostart.enabled").exists())
        self.assertEqual(self.override.read_bytes(), b"new shared component")
        self.assert_other_tools_intact()

    def test_identical_entry_is_not_rewritten(self):
        (self.stage / "override.tar.gz").write_bytes(b"owned SSH component")
        os.utime(self.override, (1, 1))
        result = self.run_script("autostart.sh", "enable", str(self.stage))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.override.stat().st_mtime, 1)
        self.assertTrue((self.wol / "autostart.enabled").exists())

    def test_unowned_override_is_not_replaced(self):
        self.override.write_bytes(b"other software")
        self.assertNotEqual(self.run_script("autostart.sh", "enable", str(self.stage)).returncode, 0)
        self.assertEqual(self.override.read_bytes(), b"other software")
        self.assertFalse((self.wol / "autostart.enabled").exists())

    def test_uninstall_keeps_ssh_runtime_larktun_and_shared_entry(self):
        result = self.run_script("uninstall.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.wol.exists())
        self.assert_other_tools_intact()
        self.assertEqual(self.override.read_bytes(), b"owned SSH component")

    def test_hook_starts_wol_only_with_its_own_flag(self):
        hook = self.root / "hook.sh"
        hook.write_text(self.redirect(HOOK.decode()))
        (self.lark / "autostart.enabled").unlink()
        for directory in (self.ssh, self.lark, self.wol):
            script = directory / "start.sh"
            script.write_text("#!/bin/sh\ntouch " + str(directory / "started") + "\n")
            script.chmod(0o755)

        def started(directory):
            for _ in range(50):
                if (directory / "started").exists():
                    return True
                time.sleep(0.01)
            return False

        subprocess.run(["sh", str(hook)], check=True)
        self.assertTrue(started(self.ssh))
        self.assertFalse((self.wol / "started").exists())
        (self.wol / "autostart.enabled").touch()
        subprocess.run(["sh", str(hook)], check=True)
        self.assertTrue(started(self.wol))
        self.assertFalse((self.lark / "started").exists())


if __name__ == "__main__":
    unittest.main()
