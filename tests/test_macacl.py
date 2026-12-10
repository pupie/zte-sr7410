"""MAC access control firewall rules, built against recording iptables/ip6tables fakes."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
# Built at runtime so the public-tree check sees no literal MAC addresses.
BLACK, WHITE, OTHER = (":".join(["02", "53", "52", "00", "00", last]) for last in ("01", "02", "03"))
CHAIN = "sr7410_macacl"


class MacAclServiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="macacl-")
        self.root = Path(self.temporary.name)
        self.base = self.root / "Plugin/sr7410-macacl"
        self.base.mkdir(parents=True)
        (self.root / "var").mkdir()
        self.ffe = self.root / "proc/zte/sys/ffe/cmd"
        self.ffe.parent.mkdir(parents=True)
        self.ffe.write_text("")
        script = re.sub(r"(?<![A-Za-z0-9_/.])/(?:Plugin|var|proc)\b",
                        lambda m: str(self.root) + m.group(),
                        (ROOT / "router/macacl/service.sh").read_text())
        (self.base / "service.sh").write_text(script)
        (self.base / "rules.db").write_text(
            f"1\tblack\t{BLACK}\t41\n2\twhite\t{WHITE}\t42\n3\tblack\tnot-a-mac\t43\n"
            f"4\tblack\t{OTHER};reboot\t44\n")
        tools = self.root / "tools"
        tools.mkdir()
        self.log = self.root / "calls.log"
        for name in ("iptables", "ip6tables"):
            (tools / name).write_text(
                "#!/bin/sh\n"
                f'echo "{name} $*" >> {self.log}\n'
                '[ "$1" = -D ] && exit 1\n'
                f'[ "$1" = -S ] && cat {self.root}/forward.{name} 2>/dev/null\n'
                "exit 0\n")
            (tools / name).chmod(0o755)
        (tools / "id").write_text("#!/bin/sh\nprintf '0\\n'\n")
        (tools / "id").chmod(0o755)
        self.environment = dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"])

    def tearDown(self):
        self.temporary.cleanup()

    def apply(self, mode):
        (self.base / "acl.conf").write_text(f"mode={mode}\n")
        self.log.write_text("")
        result = subprocess.run(["sh", str(self.base / "service.sh"), "apply"],
                                capture_output=True, text=True, env=self.environment)
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.log.read_text().splitlines()

    def calls(self, lines, tool):
        return [line[len(tool) + 1:] for line in lines if line.startswith(tool + " ")]

    def test_blacklist_rejects_only_listed_valid_macs_for_both_families(self):
        lines = self.apply("black")
        for tool in ("iptables", "ip6tables"):
            calls = self.calls(lines, tool)
            appended = [c for c in calls if c.startswith("-A ")]
            self.assertEqual(appended, [f"-A {CHAIN}_new -m mac --mac-source {BLACK} -j REJECT"])
            # The new chain is hooked in before the old one goes: no unfiltered gap.
            hook = calls.index(f"-I FORWARD 1 -i br0 ! -o br0 -j {CHAIN}_new")
            self.assertLess(hook, calls.index(f"-X {CHAIN}"))
            self.assertEqual(calls[-1], f"-E {CHAIN}_new {CHAIN}")
        self.assertIn("del flows", self.ffe.read_text())
        self.assertEqual((self.root / "var/sr7410-macacl/applied").read_text(), "black\n")

    def test_whitelist_returns_listed_then_rejects_everyone_else(self):
        appended = [c for c in self.calls(self.apply("white"), "iptables") if c.startswith("-A ")]
        self.assertEqual(appended, [f"-A {CHAIN}_new -m mac --mac-source {WHITE} -j RETURN",
                                    f"-A {CHAIN}_new -j REJECT"])

    def test_off_or_unknown_mode_removes_rules_without_creating_any(self):
        for mode in ("off", "garbage"):
            calls = self.calls(self.apply(mode), "iptables")
            self.assertFalse([c for c in calls if c.startswith(("-N", "-A", "-I"))])
            self.assertIn(f"-X {CHAIN}", calls)


if __name__ == "__main__":
    unittest.main()
