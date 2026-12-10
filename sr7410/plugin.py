"""Shared host-side plumbing for /Plugin/sr7410-<name> tools installed over SSH.

A plugin is a directory router/<name>/ with plugin.conf and optionally
service.sh, purge-hook.sh and web/{page.js,data.lua}. The lifecycle scripts
(install, start, stop, uninstall, autostart) come from router/common/ and are
identical for every plugin, so adding or removing one never touches another.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import gzip
import hashlib
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import tarfile
import tempfile
from .boot import make_boot_bundle
from .larktun import SSH
from .runtime import ROOT, write_archive

SSH_BASE = "/Plugin/sr7410-ssh"
OVERRIDE = "/Plugin/apps/dlspeed_rt.tar.gz"
COMMON = ROOT / "router/common"
LIFECYCLE = ("install.sh", "start.sh", "stop.sh", "uninstall.sh", "autostart.sh")
OPTIONAL = ("service.sh", "purge-hook.sh", "web/page.js", "web/data.lua")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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

    def check(self, command: str) -> bool:
        return self.run(command + " && echo ok || echo no").strip() == b"ok"

    def script(self, command: str, timeout=120) -> str:
        """Run a device script of this repository; its stderr holds no secrets, so show it."""
        result = subprocess.run(self.arguments + [command], capture_output=True, timeout=timeout)
        output = result.stdout.decode("utf-8", "replace").strip()
        if result.returncode:
            detail = result.stderr.decode("utf-8", "replace").strip() or output
            raise RuntimeError(f"路由器脚本失败（exit {result.returncode}）：{detail}")
        return output


@contextmanager
def stage(ssh, name: str):
    path = f"/var/sr7410-{name}-setup-" + secrets.token_hex(8)
    ssh.run("umask 077; mkdir " + path)
    try:
        yield path
    finally:
        try:
            ssh.run("rm -rf " + path)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            pass


def plugin_name(name: str) -> str:
    if not re.fullmatch(r"[a-z0-9]+", name) or name in ("ssh", "web"):
        raise ValueError("Invalid plugin name")
    return name


def plugin_files(name: str, extra: dict[str, bytes] | None = None) -> dict[str, bytes]:
    """Package contents for router/<name>/ plus the shared lifecycle scripts."""
    source = ROOT / "router" / plugin_name(name)
    conf = (source / "plugin.conf").read_text(encoding="utf-8")
    if f"\nNAME={name}\n" not in "\n" + conf:
        raise ValueError(f"router/{name}/plugin.conf must set NAME={name}")
    files = {"plugin.conf": conf.encode()}
    for script in LIFECYCLE:
        files[script] = (COMMON / script).read_bytes()
    for relative in OPTIONAL:
        if (source / relative).is_file():
            files[relative] = (source / relative).read_bytes()
    files.update(extra or {})
    # Content-addressed, so status can tell whether the router runs this build.
    digest = sha256(b"".join(k.encode() + b"\0" + v for k, v in sorted(files.items())))[:16]
    files["VERSION"] = f"sr7410-{name}-{digest}\n".encode()
    return files


def upload_and_run(ssh, name: str, files: dict[str, bytes], label: str):
    with tempfile.TemporaryDirectory(prefix=f"sr7410-{name}-build-") as temporary:
        archive = Path(temporary) / "payload.tar.gz"
        write_archive(archive, files, {})
        with stage(ssh, name) as remote:
            print(f"通过 SSH 上传{label}组件...", flush=True)
            ssh.upload(remote + "/payload.tar.gz", archive.read_bytes())
            ssh.run("mkdir " + remote + "/payload && tar -xzf " + remote +
                    "/payload.tar.gz -C " + remote + "/payload", timeout=60)
            return ssh.script("cd " + remote + "/payload && sh install.sh")


def remote_version(ssh, base: str) -> str:
    return ssh.run("cat " + base + "/VERSION 2>/dev/null || true").decode().strip()


def enable_autostart(ssh, name: str):
    """Set the plugin flag; refresh the shared boot bundle if it predates the plugin loop."""
    base = "/Plugin/sr7410-" + plugin_name(name)
    if not ssh.check("test -f " + base + "/VERSION"):
        raise ValueError("尚未安装")
    if not ssh.check("test -f " + SSH_BASE + "/autostart.enabled && test -f " + OVERRIDE +
                     " && test ! -L " + OVERRIDE + " && cmp -s " + OVERRIDE + " " +
                     SSH_BASE + "/boot-created.tar.gz"):
        raise ValueError("需要先启用本仓库 SSH 的开机自启（scripts/router.py enable-autostart）")
    stock = ssh.read("/etc/dlspeed_rt.tar.gz")
    previous = ssh.read(OVERRIDE)
    override = make_boot_bundle(stock)
    with stage(ssh, name) as remote:
        for file_name, data in (("stock.tar.gz", stock), ("previous.tar.gz", previous),
                                ("override.tar.gz", override)):
            ssh.upload(remote + "/" + file_name, data)
        print(ssh.script("sh " + base + "/autostart.sh enable " + shlex.quote(remote)))
    print("已接入本仓库的共享 SSH 自启入口；请自行重启后验证。关闭 SSH 自启也会停止它的开机启动。")


def lifecycle_main(name: str, label: str, description: str, install, status, add_arguments=None,
                   extra_actions=None):
    """Common CLI: install/status/start/stop/enable-autostart/disable-autostart/uninstall."""
    base = "/Plugin/sr7410-" + plugin_name(name)
    extra_actions = extra_actions or {}
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("action", choices=("install", "status", "start", "stop", "enable-autostart",
                                         "disable-autostart", "uninstall", *extra_actions))
    parser.add_argument("--client-dir", type=Path, default=Path("private/ssh"))
    parser.add_argument("--ssh-host", help="改用 ~/.ssh/config 中已可登录的主机别名，例如 sr7410")
    if add_arguments:
        add_arguments(parser)
    args = parser.parse_args()
    try:
        ssh = RouterSSH(args.client_dir.expanduser(), args.ssh_host)
        if args.action == "install":
            install(ssh, args)
            return
        if args.action == "status":
            if not status(ssh):
                parser.exit(1)
            return
        if args.action in extra_actions:
            extra_actions[args.action](ssh, args)
            return
        if not ssh.check("test -f " + base + "/VERSION"):
            parser.exit(1, f"{label}未安装\n")
        if args.action == "enable-autostart":
            enable_autostart(ssh, name)
        elif args.action == "disable-autostart":
            print(ssh.script("sh " + base + "/autostart.sh disable"))
        else:
            print(ssh.script("sh " + base + "/" + args.action + ".sh"))
    except (OSError, ValueError, RuntimeError, tarfile.TarError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"停止：{exc}\n")
