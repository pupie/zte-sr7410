"""MAC internet access control plugin (应用 → 上网控制) installed through SSH.

Blacklist or whitelist mode by source MAC for wired and wireless devices;
only LAN -> internet forwarding is filtered (router/macacl/service.sh).
"""
from __future__ import annotations
from . import web
from .plugin import lifecycle_main, plugin_files, remote_version, upload_and_run

NAME = "macacl"
BASE = "/Plugin/sr7410-macacl"


def install(ssh, args):
    checks = (
        ('test "$(id -u)" = 0 && test "$(uname -m)" = aarch64', "需要 aarch64 路由器上的 root 账号"),
        ("iptables -m mac -h >/dev/null 2>&1 && ip6tables -m mac -h >/dev/null 2>&1",
         "固件缺少 iptables/ip6tables 的 mac 匹配模块"),
        ("test -d /sys/class/net/br0/brif", "未找到 LAN 网桥 br0"),
    )
    for command, message in checks:
        if not ssh.check(command):
            raise ValueError(message)
    files = plugin_files(NAME)
    web.ensure(ssh, NAME)
    print(upload_and_run(ssh, NAME, files, "上网控制"))
    print("登录路由器后台 → 应用 → 上网控制。新安装默认“关闭”，不拦截任何设备。")


def status(ssh):
    installed = remote_version(ssh, BASE)
    if not installed:
        print("上网控制未安装")
        return False
    print("上网控制：" + installed)
    page = web.status(ssh) and ssh.check("test -f " + web.RUN + "/plugins/" + NAME)
    print("页面：" + ("已生效" if page else "未生效（运行 start）"))
    print(ssh.run("sh " + BASE + "/service.sh status").decode().strip())
    print("规则数：" + ssh.run("if [ -f " + BASE + "/rules.db ]; then wc -l < " + BASE +
                            "/rules.db; else echo 0; fi").decode().strip())
    print(ssh.run("sh " + BASE + "/autostart.sh status").decode().strip())
    return page


def off(ssh, args):
    """Recovery: switch to mode off and drop every rule, keeping the device lists."""
    if not ssh.check("test -f " + BASE + "/VERSION"):
        raise ValueError("上网控制未安装")
    ssh.script("echo mode=off > " + BASE + "/acl.conf.tmp && mv " + BASE + "/acl.conf.tmp " +
               BASE + "/acl.conf")
    print(ssh.script("sh " + BASE + "/service.sh apply"))


def main():
    lifecycle_main(NAME, "上网控制", "通过已有 SSH 安装和管理 SR7410 按 MAC 的上网控制（黑名单/白名单）",
                   install, status, extra_actions={"off": off})


if __name__ == "__main__":
    main()
