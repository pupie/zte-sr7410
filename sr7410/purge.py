"""Remove every trace of this repository from the router before resale or reset."""
from __future__ import annotations
import argparse
from pathlib import Path
import subprocess
import sys
from .runtime import ROOT
from .plugin import RouterSSH

SCRIPT = ROOT / "router/purge/purge.sh"
REMOTE = "/var/sr7410-purge.sh"
DONE = "PURGE COMPLETE"
LOCAL_HINT = """电脑上的本地文件不会自动删除，如不再需要请自行处理：
  private/ssh/（SSH 客户端配置、known_hosts、Larktun 私网 SSH 配置）
  ~/.ssh/config 中为该路由器添加的 Host 段落与专用密钥
  Larktun 控制台中的该节点（需在控制台删除）"""


def run_capture(ssh: RouterSSH, command: str, timeout: int) -> tuple[str, bool]:
    """Run without hiding output; a dropped connection still returns what arrived."""
    try:
        result = subprocess.run(ssh.arguments + [command], capture_output=True, timeout=timeout)
        return result.stdout.decode("utf-8", "replace"), result.returncode == 0
    except subprocess.TimeoutExpired as exc:
        return (exc.stdout or b"").decode("utf-8", "replace"), False


def purge(ssh: RouterSSH, dry_run: bool) -> bool:
    ssh.upload(REMOTE, SCRIPT.read_bytes())
    if dry_run:
        output, ok = run_capture(ssh, "DRY_RUN=1 sh " + REMOTE + "; rm -f " + REMOTE, 60)
        print(output.rstrip())
        return ok
    # The script ignores hang-ups and deletes itself; services carrying this
    # connection are stopped only after everything else has been removed.
    output, _ = run_capture(ssh, "sh " + REMOTE, 120)
    print(output.rstrip())
    return DONE in output


def main():
    parser = argparse.ArgumentParser(
        description="一键清理：删除本仓库在路由器上的全部内容（网络唤醒、Larktun、SSH、开机覆盖包、密钥与节点身份）")
    parser.add_argument("--client-dir", type=Path, default=Path("private/ssh"))
    parser.add_argument("--ssh-host", help="改用 ~/.ssh/config 中已可登录的主机别名，例如 sr7410")
    parser.add_argument("--dry-run", action="store_true", help="只列出将要删除的内容，不做任何修改")
    parser.add_argument("--yes", action="store_true", help="跳过确认提示")
    args = parser.parse_args()
    try:
        ssh = RouterSSH(args.client_dir.expanduser(), args.ssh_host)
        if not args.dry_run and not args.yes:
            print("将删除本仓库在路由器上的全部内容，包括 SSH 主机密钥、授权公钥、Larktun 节点身份")
            print("和网络唤醒设备列表。完成后 SSH 不再可用，需要重新开启 Telnet 才能再次安装。")
            print("建议在局域网（非 Larktun）连接下执行。")
            if not sys.stdin.isatty() or input("确认请输入 PURGE：").strip() != "PURGE":
                parser.exit(1, "已取消，未做任何修改。\n")
        if purge(ssh, args.dry_run):
            if not args.dry_run:
                print("\n清理完成。下一步：在后台恢复出厂设置（或至少重启一次），清除内存中的残留。")
                print(LOCAL_HINT)
        elif args.dry_run:
            parser.exit(1, "预览失败；请检查 SSH 连接。\n")
        else:
            parser.exit(1, "未收到完成标记：连接可能在清理途中断开。脚本在路由器上会继续执行到结束；"
                           "可重启后用 Telnet 确认 /Plugin 下已无 sr7410-* 目录。\n")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"停止：{exc}\n")


if __name__ == "__main__":
    main()
