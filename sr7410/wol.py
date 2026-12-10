"""Install the Wake-on-LAN page into the stock web UI through the pinned SSH connection."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import gzip
import hashlib
import io
import json
from pathlib import Path
import secrets
import shlex
import subprocess
import tarfile
import tempfile
from .boot import make_boot_bundle
from .larktun import SSH
from .runtime import ROOT, fetch, latest_packages, write_archive
from .wol_patch import WOL_ROUTE, patch_app_js  # noqa: F401  (re-exported for tests)

LOCK = json.loads((ROOT / "wol.lock.json").read_text(encoding="utf-8"))
BASE = "/Plugin/sr7410-wol"
SSH_BASE = "/Plugin/sr7410-ssh"
OVERRIDE = "/Plugin/apps/dlspeed_rt.tar.gz"
APP_JS = LOCK["firmware_app_js"]["path"]
PAGES = "/home/httpd/thinklua/page_mgr"
HEARTBEAT = "/home/httpd/webmodules/modules/heartbeat_lua.lua"
STAGE_PREFIX = "/var/sr7410-wol-setup-"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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


def build(stock_app: bytes, cache: Path, output: Path, latest=False) -> Path:
    if sha256(stock_app) != LOCK["firmware_app_js"]["sha256"]:
        raise ValueError("Untested firmware web UI (app.js SHA256 differs); refusing to patch")
    wol_js = (ROOT / "router/wol/wol.js").read_text(encoding="utf-8")
    patched = patch_app_js(stock_app.decode(), wol_js).encode()
    files = {
        "sbin/etherwake": etherwake_binary(cache, latest),
        "app.stock.js.gz": gzip.compress(stock_app, compresslevel=9, mtime=0),
        "app.patched.js.gz": gzip.compress(patched, compresslevel=9, mtime=0),
        "wol_data.lua": (ROOT / "router/wol/wol_data.lua").read_bytes(),
        "srp_table_modifier.lua": (ROOT / "router/wol/srp_table_modifier.lua").read_bytes(),
        "register.lua": (ROOT / "router/wol/register.lua").read_bytes(),
        "heartbeat_wrapper.lua": (ROOT / "router/wol/heartbeat_wrapper.lua").read_bytes(),
        "VERSION": (LOCK["version"] + "\n").encode(),
    }
    for script in sorted((ROOT / "router/wol").glob("*.sh")):
        files[script.name] = script.read_bytes()
    write_archive(output, files, {})
    return output


class RouterSSH(SSH):
    """Use the repository's generated client config, or an existing ~/.ssh alias."""

    def __init__(self, client_dir: Path, host: str | None):
        if host:
            self.arguments = ["ssh", "-T", host]
        else:
            super().__init__(client_dir)

    def read(self, source: str, limit=8 * 1024 * 1024):
        # Raw Dropbear transfers are slow on this router; gzip keeps 2 MiB reads short.
        quoted = shlex.quote(source)
        size = self.run("wc -c < " + quoted).strip()
        if not size.isdigit() or int(size) > limit:
            raise ValueError("Unexpected remote file size")
        data = gzip.decompress(self.run("gzip -c " + quoted, timeout=300))
        if len(data) != int(size):
            raise RuntimeError("Remote read length mismatch")
        return data


@contextmanager
def stage(ssh):
    path = STAGE_PREFIX + secrets.token_hex(8)
    ssh.run("umask 077; mkdir " + path)
    try:
        yield path
    finally:
        try:
            ssh.run("rm -rf " + path)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            pass


def install(ssh, cache: Path, latest=False):
    # Report the failing precondition instead of a bare "SSH operation failed".
    checks = (
        ('test "$(id -u)" = 0 && test "$(uname -m)" = aarch64', "需要 aarch64 路由器上的 root 账号"),
        ("test -f " + SSH_BASE + "/VERSION && test \"$(readlink /var/zsl)\" = " + SSH_BASE + "/lib",
         "需要先安装并启动本仓库的 SSH（第 7 节）"),
        ("test ! -e " + BASE + " && test ! -L " + BASE,
         "路由器上已安装网络唤醒；用 status 查看，或先 uninstall（会删除已保存设备）再安装"),
        ("test -f " + APP_JS + " && test -f " + HEARTBEAT + " && test ! -e " + PAGES + "/srp_table_modifier.lua",
         "原厂网页文件与实测固件不一致，拒绝安装"),
    )
    for command, message in checks:
        if ssh.run(command + " && echo ok || echo no").strip() != b"ok":
            raise ValueError(message)
    stock = ssh.read(APP_JS, limit=4 * 1024 * 1024)
    with tempfile.TemporaryDirectory(prefix="sr7410-wol-build-") as temporary:
        archive = build(stock, cache, Path(temporary) / "wol.tar.gz", latest)
        with stage(ssh) as remote:
            print("通过 SSH 上传网络唤醒组件...", flush=True)
            ssh.upload(remote + "/payload.tar.gz", archive.read_bytes())
            ssh.run("mkdir " + remote + "/payload && tar -xzf " + remote +
                    "/payload.tar.gz -C " + remote + "/payload", timeout=60)
            ssh.run("cd " + remote + "/payload && sh install.sh", timeout=90)
    print("已安装并生效：登录路由器后台 → 应用 → 网络唤醒。尚未启用开机自启。")


def enable_autostart(ssh):
    ssh.run("test -f " + BASE + "/VERSION && test -f " + SSH_BASE + "/autostart.enabled && "
            "test -f " + OVERRIDE + " && test ! -L " + OVERRIDE + " && "
            "cmp -s " + OVERRIDE + " " + SSH_BASE + "/boot-created.tar.gz")
    stock = ssh.read("/etc/dlspeed_rt.tar.gz")
    previous = ssh.read(OVERRIDE)
    override = make_boot_bundle(stock)
    with stage(ssh) as remote:
        for name, data in (("stock.tar.gz", stock), ("previous.tar.gz", previous),
                           ("override.tar.gz", override)):
            ssh.upload(remote + "/" + name, data)
        ssh.run(BASE + "/autostart.sh enable " + shlex.quote(remote))
    print("已接入本仓库的共享 SSH 自启入口；请自行重启，随后验证网页中的网络唤醒。")
    print("关闭共享 SSH 自启也会停止网络唤醒页面的开机加载。")


def status(ssh):
    installed = ssh.run("test -f " + BASE + "/VERSION && echo yes || echo no").strip() == b"yes"
    if not installed:
        print("网络唤醒未安装")
        return False
    targets = (APP_JS, PAGES, HEARTBEAT)
    condition = " || ".join('$2 == "' + target + '"' for target in targets)
    mounts = ssh.run("awk '" + condition + " {print $2}' /proc/mounts").decode().split()
    active = all(target in mounts for target in targets)
    print("网页覆盖：" + ("已生效" if active else f"未生效（{len(mounts)}/{len(targets)}）"))
    hosts = ssh.run("if [ -f " + BASE + "/hosts.db ]; then wc -l < " + BASE +
                    "/hosts.db; else echo 0; fi").decode().strip()
    print("已保存设备：" + hosts)
    print(ssh.run(BASE + "/autostart.sh status").decode().strip())
    return active


def main():
    parser = argparse.ArgumentParser(description="通过已有 SSH 安装和管理 SR7410 网页网络唤醒")
    parser.add_argument("action", choices=("install", "status", "start", "stop",
                                         "enable-autostart", "disable-autostart", "uninstall"))
    parser.add_argument("--client-dir", type=Path, default=Path("private/ssh"))
    parser.add_argument("--ssh-host", help="改用 ~/.ssh/config 中已可登录的主机别名，例如 sr7410")
    parser.add_argument("--cache-dir", type=Path, default=Path(".cache/wol"))
    parser.add_argument("--latest", action="store_true",
                        help="install 忽略 wol.lock.json 中的 etherwake 版本，使用 Entware 当前最新包")
    args = parser.parse_args()
    try:
        ssh = RouterSSH(args.client_dir.expanduser(), args.ssh_host)
        if args.action == "install":
            install(ssh, args.cache_dir.expanduser(), args.latest)
        elif args.action == "status":
            if not status(ssh):
                parser.exit(1, "网页覆盖未生效；已安装时可运行 start，未安装时运行 install。\n")
        elif args.action == "enable-autostart":
            enable_autostart(ssh)
        elif args.action == "disable-autostart":
            print(ssh.run(BASE + "/autostart.sh disable").decode().strip())
        elif args.action in ("start", "stop"):
            print(ssh.run(BASE + "/" + args.action + ".sh", timeout=60).decode().strip())
        elif args.action == "uninstall":
            print(ssh.run(BASE + "/uninstall.sh", timeout=60).decode().strip())
    except (OSError, ValueError, RuntimeError, tarfile.TarError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"停止：{exc}\n")


if __name__ == "__main__":
    main()
