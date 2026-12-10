"""Patch exactly one script inside this device's hash-verified stock component."""
from __future__ import annotations
import copy
import gzip
import hashlib
import io
from pathlib import PurePosixPath
import tarfile

STOCK_SHA256 = "a3cb1f4c29f1228f313b1b1f9385317fa8cc9cf58010c56b95acd10690eac241"
MONITOR = "dlspeed_rt/dlspeed_monitor.sh"
# Every tool that follows the /Plugin/sr7410-<name>/ convention and owns an
# autostart.enabled flag is started here; adding a tool never changes the hook.
PLUGIN_LOOP_MARKER = b"for flag in /Plugin/sr7410-*/autostart.enabled"
HOOK = b"""#!/bin/sh
# BEGIN SR7410 SSH AUTOSTART
if [ -f /Plugin/sr7410-ssh/autostart.enabled ]; then
    /Plugin/sr7410-ssh/start.sh >/var/sr7410-ssh-boot.log 2>&1 &
    for flag in /Plugin/sr7410-*/autostart.enabled; do
        dir=${flag%/autostart.enabled}
        name=${dir#/Plugin/sr7410-}
        case "$name" in ssh|''|*[!a-z0-9]*) continue;; esac
        [ -f "$flag" ] && [ -f "$dir/start.sh" ] || continue
        sh "$dir/start.sh" </dev/null >"/var/sr7410-$name-boot.log" 2>&1 &
    done
fi
# END SR7410 SSH AUTOSTART
"""


def make_boot_bundle(stock: bytes) -> bytes:
    if hashlib.sha256(stock).hexdigest() != STOCK_SHA256:
        raise ValueError("Untested stock component version; refusing to patch")
    target, seen, count = io.BytesIO(), set(), 0
    with tarfile.open(fileobj=io.BytesIO(stock), mode="r:gz") as source:
        with gzip.GzipFile(fileobj=target, mode="wb", mtime=0, filename="") as gz:
            with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as dest:
                for original in source:
                    member = copy.copy(original)
                    name = member.name.removeprefix("./")
                    path = PurePosixPath(name)
                    if path.is_absolute() or ".." in path.parts or path.parts[0] != "dlspeed_rt":
                        raise ValueError("Unexpected stock archive layout")
                    if name in seen:
                        raise ValueError("Duplicate stock archive member")
                    seen.add(name)
                    data = source.extractfile(original).read() if original.isfile() else None
                    if name == MONITOR:
                        if data is None or not data.startswith(b"#!/bin/sh") or b"SR7410 SSH AUTOSTART" in data:
                            raise ValueError("Unexpected stock monitor")
                        data = HOOK + data
                        member.size = len(data)
                        count += 1
                    dest.addfile(member, io.BytesIO(data) if data is not None else None)
    if count != 1:
        raise ValueError("Expected exactly one stock monitor")
    return target.getvalue()
