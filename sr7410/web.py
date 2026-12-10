"""Shared SR7410 web layer: one owner of the stock UI overlays for every plugin page.

Installed automatically by plugin tools (wol, macacl, ...). It core-patches the
verified stock app.js once (routes hook only) and owns the page_mgr modifier
and heartbeat wrapper that register plugin data endpoints in httpd.
"""
from __future__ import annotations
import argparse
import gzip
import json
from pathlib import Path
import subprocess
import tarfile
from .plugin import RouterSSH, sha256, upload_and_run, remote_version
from .runtime import ROOT
from .web_patch import patch_core

LOCK = json.loads((ROOT / "web.lock.json").read_text(encoding="utf-8"))
BASE = "/Plugin/sr7410-web"
RUN = "/var/sr7410-web"
APP_JS = LOCK["firmware_app_js"]["path"]
PAGES = "/home/httpd/thinklua/page_mgr"
HEARTBEAT = "/home/httpd/webmodules/modules/heartbeat_lua.lua"
SOURCE = ROOT / "router/web"
SOURCES = ("loader.js", "lib.lua", "register.lua", "srp_table_modifier.lua", "heartbeat_wrapper.lua",
           "refresh.sh", "stop.sh", "install.sh", "uninstall.sh")
# Verified stock copies kept by this layer, or by the WOL layout before it.
STOCK_COPIES = (BASE + "/app.stock.js.gz", "/Plugin/sr7410-wol/app.stock.js.gz")


def version() -> str:
    parts = [LOCK["firmware_app_js"]["sha256"].encode(), (ROOT / "sr7410/web_patch.py").read_bytes()]
    parts += [name.encode() + b"\0" + (SOURCE / name).read_bytes() for name in SOURCES]
    return "sr7410-web-" + sha256(b"\0".join(parts))[:16]


def check_stock(stock: bytes):
    if sha256(stock) != LOCK["firmware_app_js"]["sha256"]:
        raise ValueError("Untested firmware web UI (app.js SHA256 differs); refusing to patch")


def build(stock: bytes) -> dict[str, bytes]:
    check_stock(stock)
    core = patch_core(stock.decode()).encode()
    files = {name: (SOURCE / name).read_bytes() for name in SOURCES}
    files["app.stock.js.gz"] = gzip.compress(stock, compresslevel=9, mtime=0)
    files["app.core.js.gz"] = gzip.compress(core, compresslevel=9, mtime=0)
    files["VERSION"] = (version() + "\n").encode()
    return files


def overlaid(ssh, target: str) -> bool:
    return ssh.check(f"awk '$5 == \"{target}\" {{ f = 1 }} END {{ exit !f }}' /proc/self/mountinfo")


def read_stock(ssh) -> bytes:
    """The live file when not overlaid, else a kept copy; either must match the pinned hash."""
    if not overlaid(ssh, APP_JS):
        stock = ssh.read(APP_JS, limit=4 * 1024 * 1024)
        check_stock(stock)
        return stock
    for copy in STOCK_COPIES:
        if ssh.check("test -f " + copy):
            stock = gzip.decompress(ssh.read(copy, limit=4 * 1024 * 1024))
            if sha256(stock) == LOCK["firmware_app_js"]["sha256"]:
                return stock
    raise ValueError("原厂 app.js 已被其他组件覆盖，且找不到已校验的原厂副本；请先停止该组件")


def foreign_overlays(ssh, name: str) -> list[str]:
    """Stock files overlaid by anything other than this layer or the plugin being installed.

    An older standalone layout of `name` mounted its own overlays; its stop.sh
    releases them during the in-place upgrade, so only those are tolerated.
    """
    allowed = ("/sr7410-web/", f"/sr7410-{name}/")
    out = ssh.run("awk '$5 == \"" + APP_JS + "\" || $5 == \"" + PAGES + "\" || $5 == \"" +
                  HEARTBEAT + "\" {print $4}' /proc/self/mountinfo").decode().split()
    return [source for source in out if not source.startswith(allowed)]


def ensure(ssh, name: str) -> bool:
    """Install or upgrade the web layer when the router does not run this build."""
    foreign = foreign_overlays(ssh, name)
    if foreign:
        owners = sorted({source.strip("/").split("/")[0] for source in foreign})
        raise ValueError("原厂网页已被其他组件覆盖（" + "、".join(owners) + "）。如果是旧版网络唤醒，"
                         "请先运行 python scripts/wol_tool.py install 升级它，再安装本插件")
    if remote_version(ssh, BASE) == version():
        return False
    checks = (
        ('test "$(id -u)" = 0 && test "$(uname -m)" = aarch64', "需要 aarch64 路由器上的 root 账号"),
        ("test -f " + APP_JS + " && test -f " + HEARTBEAT + " && test -d " + PAGES,
         "原厂网页文件与实测固件不一致，拒绝安装"),
    )
    for command, message in checks:
        if not ssh.check(command):
            raise ValueError(message)
    print(upload_and_run(ssh, "web", build(read_stock(ssh)), "共享网页层"))
    return True


def status(ssh) -> bool:
    installed = remote_version(ssh, BASE)
    if not installed:
        print("共享网页层：未安装")
        return False
    print("共享网页层：" + installed + ("" if installed == version() else "（与本仓库版本不同，安装任一插件即可更新）"))
    plugins = ssh.run("ls " + RUN + "/plugins 2>/dev/null || true").decode().split()
    active = ssh.check("test -f " + RUN + "/active") and all(
        overlaid(ssh, target) for target in (APP_JS, PAGES, HEARTBEAT))
    print("网页覆盖：" + ("已生效，页面：" + "、".join(plugins) if active else "未生效"))
    return active


def main():
    parser = argparse.ArgumentParser(description="SR7410 共享网页层（插件安装时自动安装，通常无需单独使用）")
    parser.add_argument("action", choices=("status", "stop", "uninstall"))
    parser.add_argument("--client-dir", type=Path, default=Path("private/ssh"))
    parser.add_argument("--ssh-host", help="改用 ~/.ssh/config 中已可登录的主机别名，例如 sr7410")
    args = parser.parse_args()
    try:
        ssh = RouterSSH(args.client_dir.expanduser(), args.ssh_host)
        if args.action == "status":
            status(ssh)
        elif not ssh.check("test -f " + BASE + "/VERSION"):
            parser.exit(1, "共享网页层未安装\n")
        else:
            print(ssh.script("sh " + BASE + "/" + args.action + ".sh"))
    except (OSError, ValueError, RuntimeError, tarfile.TarError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"停止：{exc}\n")


if __name__ == "__main__":
    main()
