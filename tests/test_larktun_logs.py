import shutil
import subprocess
import tempfile
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
FILTER = ROOT / "router/larktun/filter-log.sh"


@unittest.skipUnless(shutil.which("sh"), "POSIX sh is required")
class LarktunLogFilterTests(unittest.TestCase):
    def test_discards_rate_limited_noise_and_keeps_diagnostics(self):
        source = (
            b'2026/12/18 23:39:29 [RATELIMIT] format("control JSON")\n'
            b'2026/12/18 23:39:30 [RATELIMIT] format("control JSON") (10 dropped)\n'
            b'2026/12/18 23:39:31 control: PollNetMap: unexpected EOF\n'
            b'2026/12/18 23:39:32 magicsock: connected to DERP\n'
        )
        with tempfile.TemporaryDirectory() as temporary:
            log = Path(temporary) / "daemon.log"
            result = subprocess.run(
                ["sh", str(FILTER), str(log)],
                input=source,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                log.read_bytes(),
                b"2026/12/18 23:39:31 control: PollNetMap: unexpected EOF\n"
                b"2026/12/18 23:39:32 magicsock: connected to DERP\n",
            )

    def test_rejects_missing_log_argument(self):
        result = subprocess.run(["sh", str(FILTER)], capture_output=True)
        self.assertEqual(result.returncode, 2)
