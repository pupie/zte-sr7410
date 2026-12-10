import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
import subprocess
from unittest.mock import patch
from sr7410.boot import HOOK, MONITOR, make_boot_bundle
from sr7410.runtime import fetch, latest_packages, package_files, relocate, write_archive


def archive(items):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as output:
        for name, data, mode in items:
            member = tarfile.TarInfo(name)
            member.size, member.mode = len(data), mode
            output.addfile(member, io.BytesIO(data))
    return buffer.getvalue()


class RuntimeTests(unittest.TestCase):
    def test_release_download_is_verified_and_then_works_offline(self):
        data = b"fixed public dependency"
        package = {"filename": "test.ipk", "sha256": hashlib.sha256(data).hexdigest()}
        url = "https://github.com/OwnDing/zte-sr7410/releases/download/ssh-deps-v1/"
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            with patch("sr7410.runtime.shutil.which", return_value="curl"), \
                    patch("sr7410.runtime.subprocess.run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, stdout=data)
                self.assertEqual(fetch(package, url, cache), data)
                self.assertEqual(run.call_args.args[0][-1], url + "test.ipk")
            with patch("sr7410.runtime.subprocess.run", side_effect=AssertionError("offline")):
                self.assertEqual(fetch(package, url, cache), data)

    def test_replaced_package_is_rejected_without_writing_cache(self):
        package = {"filename": "test.ipk", "sha256": hashlib.sha256(b"old").hexdigest()}
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            with patch("sr7410.runtime.shutil.which", return_value="curl"), \
                    patch("sr7410.runtime.subprocess.run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, stdout=b"new")
                with self.assertRaisesRegex(ValueError, "Package SHA256 mismatch"):
                    fetch(package, "https://example.invalid/", cache)
            self.assertEqual(list(cache.iterdir()), [])

    def test_corrupt_cache_is_rejected_without_network_fallback(self):
        package = {"filename": "test.ipk", "sha256": hashlib.sha256(b"old").hexdigest()}
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / "test.ipk").write_bytes(b"replaced")
            with patch("sr7410.runtime.subprocess.run", side_effect=AssertionError("network")):
                with self.assertRaisesRegex(ValueError, "Cached package SHA256 mismatch"):
                    fetch(package, "https://example.invalid/", cache)

    def test_missing_release_asset_fails_without_writing_cache(self):
        package = {"filename": "test.ipk", "sha256": "0" * 64}
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            with patch("sr7410.runtime.shutil.which", return_value="curl"), \
                    patch("sr7410.runtime.subprocess.run", side_effect=subprocess.CalledProcessError(22, "curl")):
                with self.assertRaisesRegex(OSError, "pinned GitHub Release"):
                    fetch(package, "https://example.invalid/", cache)
            self.assertEqual(list(cache.iterdir()), [])

    def test_unknown_binary_is_never_patched(self):
        with self.assertRaisesRegex(ValueError, "upstream binary"):
            relocate("sbin/dropbear", b"/opt/lib fake ELF")

    def test_latest_relocates_new_build_but_keeps_path_count_checks(self):
        data = b"/opt/lib/a\0/opt/lib/b\0/opt/lib\0/opt/etc/x\0/opt/etc/y\0/opt/etc/z\0"
        result = relocate("sbin/dropbear", data, latest=True)
        self.assertEqual(len(result), len(data))
        self.assertNotIn(b"/opt/", result)
        with self.assertRaisesRegex(ValueError, "relocation counts"):
            relocate("sbin/dropbear", b"/opt/lib only once", latest=True)

    def test_latest_packages_reads_current_index_entries(self):
        index = (b"Package: dropbear\nVersion: 2\nFilename: dropbear_2.ipk\nSHA256sum: AB\n"
                 b"Description: multi\n line\n\nPackage: libc\nFilename: libc.ipk\nSHA256sum: cd\n")
        with patch("sr7410.runtime.download_bytes", return_value=index):
            found = latest_packages(["libc", "dropbear"], "https://mirror.invalid/")
            self.assertEqual([p["filename"] for p in found], ["libc.ipk", "dropbear_2.ipk"])
            self.assertEqual(found[1]["sha256"], "ab")
            with self.assertRaisesRegex(ValueError, "missing"):
                latest_packages(["libssp"], "https://mirror.invalid/")

    def test_latest_index_announces_download_and_hints_on_timeout(self):
        from contextlib import redirect_stdout
        output = io.StringIO()
        with patch("sr7410.runtime.download_bytes", side_effect=OSError("timeout")) as download, \
                redirect_stdout(output):
            with self.assertRaisesRegex(OSError, "--latest"):
                latest_packages(["libc"], "https://mirror.invalid/")
        self.assertIn("正在下载 Entware 索引", output.getvalue())
        self.assertGreater(download.call_args.kwargs["max_time"], 60)

    def test_ipk_only_reads_allowlist(self):
        payload = archive([("../../outside", b"evil", 0o755),
                           ("./opt/sbin/dropbear", b"ELF", 0o755)])
        self.assertEqual(package_files(archive([("./data.tar.gz", payload, 0o644)])),
                         {"sbin/dropbear": b"ELF"})

    def test_build_reproducibility_and_no_host_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            first, second = Path(directory) / "a.gz", Path(directory) / "b.gz"
            for path in (first, second):
                write_archive(path, {"sbin/a": b"data"}, {"sbin/b": "a"})
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with tarfile.open(first) as output:
                for member in output:
                    self.assertEqual((member.uid, member.gid, member.uname, member.gname, member.mtime),
                                     (0, 0, "", "", 0))

    def test_loader_and_binaries_are_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runtime.tar.gz"
            write_archive(path, {"lib/ld-2.27.so": b"ld", "sbin/dropbear": b"ELF",
                                 "start.sh": b"#!/bin/sh\n", "settings.conf": b"x"}, {})
            with tarfile.open(path) as output:
                modes = {m.name: m.mode for m in output}
            self.assertEqual(modes, {"lib/ld-2.27.so": 0o755, "sbin/dropbear": 0o755,
                                     "start.sh": 0o755, "settings.conf": 0o644})

    def test_unknown_stock_bundle_rejected(self):
        with self.assertRaisesRegex(ValueError, "Untested"):
            make_boot_bundle(b"not the tested vendor bundle")

    def test_boot_changes_only_monitor_and_preserves_modes(self):
        old_script = b"#!/bin/sh\nprintf vendor\n"
        stock = archive([(MONITOR, old_script, 0o751),
                         ("dlspeed_rt/data", b"unchanged", 0o640)])
        with patch("sr7410.boot.STOCK_SHA256", hashlib.sha256(stock).hexdigest()):
            changed = make_boot_bundle(stock)
        with tarfile.open(fileobj=io.BytesIO(changed)) as result:
            self.assertEqual(result.extractfile(MONITOR).read(), HOOK + old_script)
            self.assertEqual(result.getmember(MONITOR).mode, 0o751)
            self.assertEqual(result.extractfile("dlspeed_rt/data").read(), b"unchanged")
            self.assertEqual(result.getmember("dlspeed_rt/data").mode, 0o640)
            self.assertEqual(len(result.getmembers()), 2)

    def test_invalid_stock_layout_rejected_even_with_matching_hash(self):
        stock = archive([("../../outside", b"data", 0o644), (MONITOR, b"#!/bin/sh\n", 0o755)])
        with patch("sr7410.boot.STOCK_SHA256", hashlib.sha256(stock).hexdigest()):
            with self.assertRaisesRegex(ValueError, "layout"):
                make_boot_bundle(stock)
