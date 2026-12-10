import hashlib
import io
from pathlib import Path
import tarfile
import unittest
from unittest import mock

from sr7410 import wol

class StatusTest(unittest.TestCase):
    def test_not_installed_reports_cleanly_without_calling_missing_scripts(self):
        ssh = mock.Mock()
        ssh.run.return_value = b"\n"
        with mock.patch("builtins.print") as printed:
            self.assertFalse(wol.status(ssh))
        ssh.run.assert_called_once()
        printed.assert_called_once_with("网络唤醒未安装")


def fake_ipk(binary: bytes) -> bytes:
    def tar_gz(name, data):
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w:gz") as archive:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        return raw.getvalue()
    return tar_gz("./data.tar.gz", tar_gz("./opt/bin/etherwake", binary))


class EtherwakeTest(unittest.TestCase):
    def binary(self, paths=b"/opt/lib/ld-linux-aarch64.so.1\0/opt/lib\0"):
        return b"\x7fELF\x02\x01" + b"\0" * 12 + b"\xb7\x00" + b"\0" * 12 + paths

    def relocate(self, binary):
        item = dict(wol.LOCK["etherwake"], binary_bytes=len(binary),
                    binary_sha256=hashlib.sha256(binary).hexdigest())
        with mock.patch.dict(wol.LOCK, etherwake=item), \
                mock.patch.object(wol, "fetch", return_value=fake_ipk(binary)):
            return wol.etherwake_binary(Path("unused"))

    def test_relocates_only_interpreter_and_rpath_keeping_length(self):
        binary = self.binary()
        result = self.relocate(binary)
        self.assertEqual(len(result), len(binary))
        self.assertEqual(result.count(b"/var/zsl"), 2)
        self.assertNotIn(b"/opt/", result)

    def test_rejects_unexpected_paths_or_hash(self):
        with self.assertRaises(ValueError):
            self.relocate(self.binary(b"/opt/lib\0/opt/etc/ethers\0"))
        with mock.patch.object(wol, "fetch", return_value=fake_ipk(self.binary())):
            with self.assertRaises(ValueError):
                wol.etherwake_binary(Path("unused"))


class BuildTest(unittest.TestCase):
    def test_plugin_package_has_shared_lifecycle_page_and_endpoint(self):
        with mock.patch.object(wol, "etherwake_binary", return_value=b"ELF"):
            files = wol.build(Path("unused"))
        for name in ("install.sh", "start.sh", "stop.sh", "autostart.sh", "uninstall.sh",
                     "plugin.conf", "web/page.js", "web/data.lua", "sbin/etherwake", "VERSION"):
            self.assertIn(name, files)
        self.assertIn(b'name: "wol"', files["web/page.js"])
        self.assertNotIn("app.stock.js.gz", files)


if __name__ == "__main__":
    unittest.main()
