import gzip
import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest import mock

from sr7410 import wol

VPN = '{title:ri.vpn_001,component:function(){return x},name:"vpn",showSubPage:!0}'
WOL_JS = "window.SR7410_WOL=function(){};\n"


class StatusTest(unittest.TestCase):
    def test_not_installed_reports_cleanly_without_calling_missing_scripts(self):
        ssh = mock.Mock()
        ssh.run.return_value = b"no\n"
        with mock.patch("builtins.print") as printed:
            self.assertFalse(wol.status(ssh))
        ssh.run.assert_called_once()
        printed.assert_called_once_with("网络唤醒未安装")


class PatchAppJsTest(unittest.TestCase):
    def test_prepends_component_and_adds_route_after_vpn(self):
        patched = wol.patch_app_js("subitems:[" + VPN + "]}", WOL_JS)
        self.assertTrue(patched.startswith(WOL_JS.rstrip() + "\n;"))
        self.assertTrue(patched.endswith("subitems:[" + VPN + "," + wol.WOL_ROUTE + "]}"))

    def test_rejects_unexpected_or_already_patched_builds(self):
        for source in ("no vpn here", VPN + VPN, wol.patch_app_js(VPN, WOL_JS)):
            with self.assertRaises(ValueError):
                wol.patch_app_js(source, WOL_JS)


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
    def test_refuses_untested_firmware(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(ValueError):
                wol.build(b"different app.js", Path(temporary), Path(temporary) / "out.tar.gz")

    def test_payload_contains_verified_stock_and_patched_app(self):
        stock = ("x" + VPN).encode()
        lock = dict(wol.LOCK["firmware_app_js"], sha256=hashlib.sha256(stock).hexdigest())
        with tempfile.TemporaryDirectory() as temporary, \
                mock.patch.dict(wol.LOCK, firmware_app_js=lock), \
                mock.patch.object(wol, "etherwake_binary", return_value=b"ELF"):
            output = wol.build(stock, Path(temporary), Path(temporary) / "out.tar.gz")
            with tarfile.open(output) as archive:
                names = set(archive.getnames())
                stored = gzip.decompress(archive.extractfile("app.stock.js.gz").read())
                patched = gzip.decompress(archive.extractfile("app.patched.js.gz").read()).decode()
                etherwake_mode = archive.getmember("sbin/etherwake").mode
        self.assertEqual(stored, stock)
        self.assertIn(wol.WOL_ROUTE, patched)
        self.assertEqual(etherwake_mode, 0o755)
        for name in ("install.sh", "start.sh", "stop.sh", "autostart.sh", "uninstall.sh",
                     "wol_data.lua", "srp_table_modifier.lua", "register.lua", "heartbeat_wrapper.lua", "VERSION"):
            self.assertIn(name, names)


if __name__ == "__main__":
    unittest.main()
