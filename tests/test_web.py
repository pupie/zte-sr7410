import gzip
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from sr7410 import plugin, web
from sr7410.web_patch import ROUTES_HOOK, VPN_ANCHOR, assemble, patch_core

VPN = '{title:ri.vpn_001,component:function(){return x},' + VPN_ANCHOR
STOCK = "x={subitems:[" + VPN + "]}"


class PatchCoreTest(unittest.TestCase):
    def test_routes_hook_extends_the_menu_array_right_after_vpn(self):
        self.assertEqual(patch_core(STOCK), "x={subitems:[" + VPN + "]" + ROUTES_HOOK + "}")

    def test_rejects_unexpected_or_already_patched_builds(self):
        for source in ("no vpn here", STOCK + STOCK, patch_core(STOCK), STOCK + "SR7410_WOL"):
            with self.assertRaises(ValueError):
                patch_core(source)

    def test_assemble_wraps_each_page_in_name_order(self):
        app = assemble("L", {"wol": "W", "macacl": "M"}, "CORE")
        self.assertLess(app.index("\nM\n"), app.index("\nW\n"))
        self.assertEqual(app.count("try{"), 2)
        self.assertTrue(app.startswith("L") and app.endswith("\n;CORE"))


class WebBuildTest(unittest.TestCase):
    def test_refuses_untested_firmware(self):
        with self.assertRaises(ValueError):
            web.build(b"different app.js")

    def test_keeps_verified_stock_and_core_patch_without_plugin_code(self):
        stock = STOCK.encode()
        lock = dict(web.LOCK["firmware_app_js"], sha256=hashlib.sha256(stock).hexdigest())
        with mock.patch.dict(web.LOCK, firmware_app_js=lock):
            files = web.build(stock)
            expected_version = web.version()
        self.assertEqual(gzip.decompress(files["app.stock.js.gz"]), stock)
        self.assertEqual(gzip.decompress(files["app.core.js.gz"]).decode(), patch_core(STOCK))
        self.assertEqual(files["VERSION"].decode().strip(), expected_version)
        for name in web.SOURCES:
            self.assertIn(name, files)


class EnsureTest(unittest.TestCase):
    def ssh(self, sources):
        ssh = mock.Mock()
        ssh.run.return_value = "\n".join(sources).encode()
        return ssh

    def test_refuses_overlays_of_other_tools_before_changing_anything(self):
        ssh = self.ssh(["/sr7410-wol/app.js", "/sr7410-wol/page_mgr"])
        with self.assertRaises(ValueError):
            web.ensure(ssh, "macacl")
        ssh.upload.assert_not_called()

    def test_tolerates_own_layer_and_older_layout_of_same_plugin(self):
        self.assertEqual(web.foreign_overlays(self.ssh(["/sr7410-wol/app.js"]), "wol"), [])
        self.assertEqual(web.foreign_overlays(self.ssh(["/sr7410-web/app.js"]), "macacl"), [])


class PluginFilesTest(unittest.TestCase):
    def test_version_follows_content(self):
        first = plugin.plugin_files("macacl")
        again = plugin.plugin_files("macacl")
        changed = plugin.plugin_files("macacl", {"extra": b"1"})
        self.assertEqual(first["VERSION"], again["VERSION"])
        self.assertNotEqual(first["VERSION"], changed["VERSION"])
        for name in plugin.LIFECYCLE + ("service.sh", "purge-hook.sh", "web/page.js", "web/data.lua"):
            self.assertIn(name, first)

    def test_rejects_reserved_or_mismatched_names(self):
        for name in ("ssh", "web", "Bad", "a-b"):
            with self.assertRaises(ValueError):
                plugin.plugin_files(name)
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "router/demo"
            source.mkdir(parents=True)
            (source / "plugin.conf").write_text("NAME=other\n")
            with mock.patch.object(plugin, "ROOT", Path(temporary)):
                with self.assertRaises(ValueError):
                    plugin.plugin_files("demo")


if __name__ == "__main__":
    unittest.main()
