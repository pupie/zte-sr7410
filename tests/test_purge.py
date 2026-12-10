"""One-pass purge must remove only this repository's files, in any state."""
import gzip
import io
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HOOKED = b"#!/bin/sh\n# BEGIN SR7410 SSH AUTOSTART\n# END SR7410 SSH AUTOSTART\nstock loop\n"
STOCK_MONITOR = b"stock loop\n"


def bundle(monitor: bytes) -> bytes:
    raw = io.BytesIO()
    with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz, tarfile.open(fileobj=gz, mode="w") as tar:
        info = tarfile.TarInfo("dlspeed_rt/dlspeed_monitor.sh")
        info.size = len(monitor)
        tar.addfile(info, io.BytesIO(monitor))
    return raw.getvalue()


class PurgeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="sr7410-purge-")
        self.root = Path(self.temporary.name)
        p = self.path
        for directory in ("Plugin/sr7410-ssh/lib", "Plugin/sr7410-larktun", "Plugin/sr7410-wol",
                          "Plugin/apps/pugongying", "Plugin/dlspeed_rt", "var/sr7410-wol",
                          "var/sr7410-ssh", "var/sr7410-larktun", "var/pts", "etc", "proc"):
            p(directory).mkdir(parents=True, exist_ok=True)
        p("Plugin/sr7410-ssh/dropbear_ed25519_host_key").write_text("secret")
        p("Plugin/sr7410-larktun/larktund.state").write_text("node identity")
        p("Plugin/sr7410-wol/hosts.db").write_text("devices")
        p("Plugin/apps/pugongying/start.sh").write_text("third party")
        p("Plugin/dlspeed_rt/settings.xml").write_text("vendor data")
        p("Plugin/dlspeed_rt/dlspeed_monitor.sh").write_bytes(HOOKED)
        p("etc/dlspeed_rt.tar.gz").write_bytes(bundle(STOCK_MONITOR))
        p("Plugin/apps/dlspeed_rt.tar.gz").write_bytes(bundle(HOOKED))
        p("Plugin/sr7410-ssh/boot-created.tar.gz").write_bytes(bundle(HOOKED))
        p("var/sr7410-ssh-boot.log").write_text("log")
        p("var/zsl").symlink_to(p("Plugin/sr7410-ssh/lib"))
        p("var/zse").symlink_to(p("etc"))
        p("var/other").symlink_to(p("etc"))
        self.mounts = [("/sr7410-wol/heartbeat_lua.lua", "home/httpd/webmodules/modules/heartbeat_lua.lua"),
                       ("/sr7410-wol/app.js", "home/httpd/public/jquery/static/js/app.6beff39.js"),
                       ("/sr7410-wol/page_mgr", "home/httpd/thinklua/page_mgr")]
        p("proc/self").mkdir()
        self.write_mountinfo()
        tools = self.root / "tools"
        tools.mkdir()
        self.umounts = self.root / "umount.calls"
        for name, body in (("id", "printf '0\\n'"), ("umount", f'echo "$*" >> {self.umounts}'),
                           ("sleep", "exit 0")):
            (tools / name).write_text(f"#!/bin/sh\n{body}\n")
            (tools / name).chmod(0o755)
        self.environment = dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"])

    def write_mountinfo(self):
        lines = ["16 1 31:5 / / ro,relatime - jffs2 /dev/root ro\n",
                 "20 16 0:15 / /var rw,relatime - tmpfs tmpfs rw\n",
                 # A vendor bind mount from another tmpfs path must be left alone.
                 "21 16 0:15 /vendor /home/httpd/vendor rw,relatime - tmpfs tmpfs rw\n"]
        lines += [f"{30 + i} 16 0:15 {source} {self.path(target)} rw,relatime - tmpfs tmpfs rw\n"
                  for i, (source, target) in enumerate(self.mounts)]
        self.path("proc/self/mountinfo").write_text("".join(lines))

    def path(self, relative):
        return self.root / relative

    def tearDown(self):
        self.temporary.cleanup()

    def run_purge(self, dry_run=False):
        script = self.path("var/sr7410-purge.sh")
        script.write_text(re.sub(r"(?<![A-Za-z0-9_/])/(?:Plugin|var|etc|apps|home|proc)\b",
                                 lambda m: str(self.root) + m.group(),
                                 (ROOT / "router/purge/purge.sh").read_text()))
        environment = dict(self.environment, DRY_RUN="1" if dry_run else "0")
        return subprocess.run(["sh", str(script)], capture_output=True, env=environment, text=True)

    def assert_foreign_intact(self):
        self.assertEqual(self.path("Plugin/apps/pugongying/start.sh").read_text(), "third party")
        self.assertEqual(self.path("Plugin/dlspeed_rt/settings.xml").read_text(), "vendor data")
        self.assertTrue(self.path("var/other").is_symlink())

    def test_full_purge_leaves_no_repository_trace(self):
        result = self.run_purge()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PURGE COMPLETE", result.stdout)
        for gone in ("Plugin/sr7410-ssh", "Plugin/sr7410-larktun", "Plugin/sr7410-wol",
                     "Plugin/apps/dlspeed_rt.tar.gz", "var/sr7410-wol", "var/sr7410-ssh",
                     "var/sr7410-larktun", "var/sr7410-ssh-boot.log", "var/zsl", "var/zse",
                     "var/sr7410-purge.sh"):
            self.assertFalse(os.path.lexists(self.path(gone)), gone)
        self.assertEqual(self.path("Plugin/dlspeed_rt/dlspeed_monitor.sh").read_bytes(), STOCK_MONITOR)
        umounted = self.umounts.read_text().splitlines()
        self.assertEqual(len(umounted), 3)
        self.assertNotIn("vendor", "".join(umounted))
        self.assert_foreign_intact()

    def test_future_tool_following_convention_is_found_automatically(self):
        p = self.path
        p("Plugin/sr7410-newtool/bin").mkdir(parents=True)
        p("Plugin/sr7410-newtool/bin/daemon").write_text("binary")
        p("Plugin/sr7410-newtool/purge-hook.sh").write_text(
            f"#!/bin/sh\n[ \"$DRY_RUN\" = 1 ] || touch {self.root}/hook.ran\n")
        p("var/sr7410-newtool-cache").mkdir()
        p("var/nt").symlink_to(p("Plugin/sr7410-newtool/bin"))
        self.mounts.append(("/sr7410-newtool/page.js", "home/httpd/new.js"))
        self.write_mountinfo()
        processes = {
            999901: (p("Plugin/sr7410-newtool/bin/daemon"), ["daemon"]),
            999902: (Path("/bin/busybox"), ["/bin/sh", str(p("Plugin/sr7410-newtool/start.sh"))]),
            999903: (Path("/bin/busybox"), ["sh", "-c", "grep /Plugin/sr7410-newtool x"]),
            999904: (Path("/bin/busybox"), ["sh", str(p("var/sr7410-purge.sh"))]),
        }
        for pid, (exe, argv) in processes.items():
            p(f"proc/{pid}").mkdir()
            p(f"proc/{pid}/exe").symlink_to(exe)
            p(f"proc/{pid}/cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
        result = self.run_purge()
        self.assertEqual(result.returncode, 0, result.stderr)
        for gone in ("Plugin/sr7410-newtool", "var/sr7410-newtool-cache", "var/nt"):
            self.assertFalse(os.path.lexists(p(gone)), gone)
        self.assertTrue(p("hook.ran").exists())
        self.assertIn(str(p("home/httpd/new.js")), self.umounts.read_text())
        self.assertNotIn("vendor", self.umounts.read_text())
        self.assertIn("kill 999901", result.stdout)
        self.assertIn("kill 999902", result.stdout)
        self.assertNotIn("kill 999903", result.stdout)
        self.assertNotIn("kill 999904", result.stdout)
        self.assert_foreign_intact()

    def test_foreign_boot_bundle_is_kept(self):
        foreign = bundle(b"other software\n")
        self.path("Plugin/apps/dlspeed_rt.tar.gz").write_bytes(foreign)
        result = self.run_purge()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.path("Plugin/apps/dlspeed_rt.tar.gz").read_bytes(), foreign)
        self.assertIn("belongs to other software", result.stdout)
        self.assertFalse(self.path("Plugin/sr7410-ssh").exists())

    def test_post_factory_reset_leftovers_are_cleaned(self):
        # The vendor reset already removed /Plugin/apps/*; tools' own uninstallers would refuse.
        self.path("Plugin/apps/dlspeed_rt.tar.gz").unlink()
        result = self.run_purge()
        self.assertEqual(result.returncode, 0, result.stderr)
        for gone in ("Plugin/sr7410-ssh", "Plugin/sr7410-larktun", "Plugin/sr7410-wol"):
            self.assertFalse(self.path(gone).exists(), gone)
        self.assert_foreign_intact()

    def test_dry_run_changes_nothing(self):
        before = sorted(str(p) for p in self.root.rglob("*") if p.name != "sr7410-purge.sh")
        result = self.run_purge(dry_run=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("would: rm -rf", result.stdout)
        after = sorted(str(p) for p in self.root.rglob("*")
                       if p.name not in ("sr7410-purge.sh", "sr7410-purge.log"))
        self.assertEqual(before, after)
        self.assertEqual(self.path("Plugin/dlspeed_rt/dlspeed_monitor.sh").read_bytes(), HOOKED)
        self.assertFalse(self.umounts.exists())


if __name__ == "__main__":
    unittest.main()
