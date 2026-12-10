"""Wake-on-LAN plugin (应用 → 网络唤醒) installed through the pinned SSH connection."""
from __future__ import annotations
import argparse
import io
import json
from pathlib import Path
import tarfile
from . import web
from .plugin import lifecycle_main, plugin_files, remote_version, sha256, upload_and_run
from .runtime import ROOT, fetch, latest_packages

LOCK = json.loads((ROOT / "wol.lock.json").read_text(encoding="utf-8"))
NAME = "wol"
BASE = "/Plugin/sr7410-wol"
SSH_BASE = "/Plugin/sr7410-ssh"


def etherwake_binary(cache: Path, latest=False) -> bytes:
    """Return Entware etherwake relocated onto the SSH runtime's libc.

    latest=True resolves the current upstream package from the Entware index
    (still checked against the index SHA256) instead of the pinned build.
    """
    item = LOCK["etherwake"]
    base_url = item["url"].rsplit("/", 1)[0] + "/"
    pinned = {"filename": item["filename"], "sha256": item["sha256"]}
    if latest:
        pinned = latest_packages(["etherwake"], base_url)[0]
        cache = cache / "latest"
        print(f"未锁定的最新包：{pinned['filename']}  SHA256 {pinned['sha256']}", flush=True)
        stale = cache / pinned["filename"]
        if stale.exists() and sha256(stale.read_bytes()) != pinned["sha256"]:
            stale.unlink()
    package = fetch(pinned, base_url, cache)
    with tarfile.open(fileobj=io.BytesIO(package), mode="r:gz") as ipk:
        members = [m for m in ipk.getmembers() if m.name.removeprefix("./") == "data.tar.gz"]
        if len(members) != 1 or not members[0].isfile():
            raise ValueError("Unsupported IPK container")
        with tarfile.open(fileobj=ipk.extractfile(members[0]), mode="r:gz") as payload:
            found = [m for m in payload.getmembers() if m.name.removeprefix("./") == item["binary_member"]]
            if len(found) != 1 or not found[0].isfile():
                raise ValueError("etherwake binary missing from package")
            data = payload.extractfile(found[0]).read()
    if not latest and (len(data) != item["binary_bytes"] or sha256(data) != item["binary_sha256"]):
        raise ValueError("Unexpected etherwake binary; use --latest to accept an untested build")
    if data[:6] != b"\x7fELF\x02\x01" or data[18:20] != b"\xb7\x00":
        raise ValueError("Expected a little-endian AArch64 ELF64")
    # Interpreter and RPATH only; /var/zsl is the SSH runtime's libc link.
    if data.count(b"/opt/lib") != 2 or b"/opt/etc" in data:
        raise ValueError("Unexpected etherwake relocation counts")
    result = data.replace(b"/opt/lib", b"/var/zsl")
    if len(result) != len(data):
        raise ValueError("Relocation changed binary length")
    return result


def build(cache: Path, latest=False) -> dict[str, bytes]:
    return plugin_files(NAME, {"sbin/etherwake": etherwake_binary(cache, latest)})


def install(ssh, args):
    checks = (
        ('test "$(id -u)" = 0 && test "$(uname -m)" = aarch64', "需要 aarch64 路由器上的 root 账号"),
        ("test -f " + SSH_BASE + "/VERSION && test \"$(readlink /var/zsl)\" = " + SSH_BASE + "/lib",
         "需要先安装并启动本仓库的 SSH（第 7 节）"),
    )
    for command, message in checks:
        if not ssh.check(command):
            raise ValueError(message)
    files = build(args.cache_dir.expanduser(), args.latest)
    web.ensure(ssh, NAME)
    # Re-running install upgrades in place (also from the older standalone
    # layout) and keeps hosts.db and the autostart flag.
    print(upload_and_run(ssh, NAME, files, "网络唤醒"))
    print("登录路由器后台 → 应用 → 网络唤醒（浏览器如仍是旧页面，请强制刷新）。")


def status(ssh):
    installed = remote_version(ssh, BASE)
    if not installed:
        print("网络唤醒未安装")
        return False
    print("网络唤醒：" + installed)
    active = web.status(ssh) and ssh.check("test -f " + web.RUN + "/plugins/" + NAME)
    print("页面：" + ("已生效" if active else "未生效（运行 start）"))
    hosts = ssh.run("if [ -f " + BASE + "/hosts.db ]; then wc -l < " + BASE +
                    "/hosts.db; else echo 0; fi").decode().strip()
    print("已保存设备：" + hosts)
    print(ssh.run("sh " + BASE + "/autostart.sh status").decode().strip())
    return active


def add_arguments(parser):
    parser.add_argument("--cache-dir", type=Path, default=Path(".cache/wol"))
    parser.add_argument("--latest", action="store_true",
                        help="install 忽略 wol.lock.json 中的 etherwake 版本，使用 Entware 当前最新包")


def main():
    lifecycle_main(NAME, "网络唤醒", "通过已有 SSH 安装和管理 SR7410 网页网络唤醒",
                   install, status, add_arguments)


if __name__ == "__main__":
    main()
