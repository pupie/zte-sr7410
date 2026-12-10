#!/usr/bin/env python3
"""Local preview of the SR7410 plugin pages under 应用 (网络唤醒, 上网控制, ...).

Serves a read-only mirror of the router's own web frontend with a mock
backend, so the new page renders with the stock layout and components.
Nothing is written to the router; --fetch only reads the router's web root.

    python scripts/web_preview.py --fetch      # first run: mirror via `ssh sr7410`
    python scripts/web_preview.py              # then open http://127.0.0.1:8410/#/app/application
"""
from __future__ import annotations

import argparse
import itertools
import json
import shlex
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sr7410.web_patch import assemble, patch_core  # noqa: E402  (same build as the router)

DEFAULT_MIRROR = ROOT / "private" / "wol-preview" / "www"
LOADER = ROOT / "router" / "web" / "loader.js"
APP_JS = "app.6beff39.js"
TAG = "sr7410_wol_data"
ACL_TAG = "sr7410_macacl_data"


def build_app(stock: str) -> str:
    """Every plugin page in the repository, assembled like router/web/refresh.sh."""
    pages = {path.parent.parent.name: path.read_text(encoding="utf-8")
             for path in (ROOT / "router").glob("*/web/page.js")}
    return assemble(LOADER.read_text(encoding="utf-8"), pages, patch_core(stock))
ROUTER_WEB_ROOT = "/home/httpd/public/jquery"


def xml_response(objects: dict[str, list[dict[str, str]]] | None = None, ok: bool = True,
                 fields: dict[str, str] | None = None) -> str:
    status = "SUCC" if ok else "FAIL"
    parts = [
        "<ajax_response_xml_root>",
        f"<IF_ERRORSTR>{status}</IF_ERRORSTR><IF_ERRORPARAM>{status}</IF_ERRORPARAM>",
        f"<IF_ERRORTYPE>{status}</IF_ERRORTYPE><IF_ERRORID>{0 if ok else -1}</IF_ERRORID>",
    ]
    for key, value in (fields or {}).items():
        parts.append(f"<{key}>{escape(value)}</{key}>")
    for name, rows in (objects or {}).items():
        if not rows:
            continue
        parts.append(f"<{name}>")
        for row in rows:
            parts.append("<Instance>")
            for key, value in row.items():
                parts.append(f"<ParaName>{escape(key)}</ParaName><ParaValue>{escape(str(value))}</ParaValue>")
            parts.append("</Instance>")
        parts.append(f"</{name}>")
    parts.append("</ajax_response_xml_root>")
    return "".join(parts)


def fake_mac(last: int) -> str:
    # Locally administered (02:...) so mock data can never match real hardware.
    return ":".join(f"{b:02X}" for b in (0x02, 0x53, 0x52, 0x74, 0x10, last))


class MockState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.ids = itertools.count(3)
        self.wol = [
            {"_InstID": "1", "Alias": "书房台式机", "MACAddress": fake_mac(1)},
            {"_InstID": "2", "Alias": "NAS", "MACAddress": fake_mac(2)},
        ]
        self.lan_devices = [
            {"_LuQUID_HostName": "DESKTOP-GAMING", "_LuQUID_MACAddress": fake_mac(3)},
            {"_LuQUID_HostName": "", "_LuQUID_MACAddress": fake_mac(4)},
            {"_LuQUID_HostName": "NAS", "_LuQUID_MACAddress": fake_mac(2)},
            {"_LuQUID_HostName": "本机笔记本", "_LuQUID_MACAddress": fake_mac(9)},
        ]
        # Mirrors router/macacl/web/data.lua, including self-lockout refusal.
        self.self_mac = fake_mac(9)
        self.acl_mode = "off"
        self.acl = [{"_InstID": "1", "List": "black", "Alias": "访客手机", "MACAddress": fake_mac(5)}]

    def acl_locks_out(self, mode: str, rules: list[dict[str, str]]) -> bool:
        listed = {(r["List"], r["MACAddress"]) for r in rules}
        if mode == "black":
            return ("black", self.self_mac) in listed
        return mode == "white" and ("white", self.self_mac) not in listed

    def acl_get(self) -> str:
        with self.lock:
            return xml_response({"OBJ_MACACL_ID": [dict(r) for r in self.acl]},
                                fields={"Mode": self.acl_mode, "Applied": self.acl_mode,
                                        "SelfMAC": self.self_mac})

    def acl_post(self, form: dict[str, str]) -> str:
        action, inst = form.get("IF_ACTION"), form.get("_InstID", "")
        with self.lock:
            mode, rules = self.acl_mode, [dict(r) for r in self.acl]
            if action == "SetMode" and form.get("Mode") in ("off", "black", "white"):
                mode = form["Mode"]
            elif action == "Apply":
                row = {"List": form.get("List", ""), "Alias": form.get("Alias", ""),
                       "MACAddress": form.get("MACAddress", "")}
                if any(r["List"] == row["List"] and r["MACAddress"] == row["MACAddress"]
                       and r["_InstID"] != inst for r in rules):
                    return xml_response(ok=False, fields={"ErrCode": "dup"})
                if inst == "-1":
                    rules.append({"_InstID": str(next(self.ids)), **row})
                else:
                    for r in rules:
                        if r["_InstID"] == inst:
                            r.update(row)
            elif action == "Delete":
                rules = [r for r in rules if r["_InstID"] != inst]
            else:
                return xml_response(ok=False, fields={"ErrCode": "invalid"})
            if self.acl_locks_out(mode, rules):
                return xml_response(ok=False, fields={"ErrCode": "self"})
            self.acl_mode, self.acl = mode, rules
            print(f"[mock] macacl mode={mode} rules={len(rules)}", flush=True)
            return xml_response()

    def wol_post(self, form: dict[str, str]) -> str:
        action = form.get("IF_ACTION")
        inst = form.get("_InstID", "")
        with self.lock:
            if action == "Apply":
                row = {"Alias": form.get("Alias", ""), "MACAddress": form.get("MACAddress", "")}
                if inst == "-1":
                    self.wol.append({"_InstID": str(next(self.ids)), **row})
                    return xml_response()
                for item in self.wol:
                    if item["_InstID"] == inst:
                        item.update(row)
                        return xml_response()
            elif action == "Delete":
                before = len(self.wol)
                self.wol = [item for item in self.wol if item["_InstID"] != inst]
                return xml_response(ok=len(self.wol) != before)
            elif action == "Wake":
                for item in self.wol:
                    if item["_InstID"] == inst:
                        print(f"[mock] magic packet -> {item['MACAddress']} ({item['Alias']})", flush=True)
                        return xml_response()
        return xml_response(ok=False)


def make_handler(mirror: Path, state: MockState):
    static_root = (mirror / "jquery").resolve()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            if "/jquery/static/" not in self.path:
                sys.stderr.write("%s\n" % (fmt % args))

        def send(self, body: str | bytes, ctype: str, status: int = 200) -> None:
            data = body.encode() if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            # The stock axios interceptor reads the session token from this header.
            self.send_header("x_xsrf_token", "preview0000000000")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            url = urlsplit(self.path)
            if url.path == "/" and not url.query:
                index = (static_root / "static" / "index.html").read_bytes()
                return self.send(index, "text/html; charset=utf-8")
            if url.path == "/" or url.path == "":
                return self.api("GET", parse_qs(url.query), {})
            return self.static(url.path)

        def do_POST(self) -> None:
            url = urlsplit(self.path)
            length = int(self.headers.get("Content-Length") or 0)
            form = {k: v[-1] for k, v in parse_qs(self.rfile.read(length).decode()).items()}
            return self.api("POST", parse_qs(url.query), form)

        def static(self, path: str) -> None:
            if not path.startswith("/jquery/"):
                return self.send("not found", "text/plain", 404)
            target = (static_root / path[len("/jquery/"):]).resolve()
            if static_root not in target.parents or not target.is_file():
                return self.send("not found", "text/plain", 404)
            types = {".js": "application/javascript; charset=utf-8", ".css": "text/css",
                     ".svg": "image/svg+xml", ".png": "image/png", ".gif": "image/gif",
                     ".woff": "font/woff", ".ttf": "font/ttf", ".html": "text/html"}
            if target.name == APP_JS:
                return self.send(build_app(target.read_text(encoding="utf-8")), types[".js"])
            return self.send(target.read_bytes(), types.get(target.suffix, "application/octet-stream"))

        def api(self, method: str, query: dict[str, list[str]], form: dict[str, str]) -> None:
            tag = (query.get("_tag") or [""])[-1]
            xml = "text/xml; charset=utf-8"
            if tag == "initial_info_json":
                data = {"loginStatus": "loginAlready", "isShowDocker": False}
                return self.send(json.dumps({"code": "0", "data": data}), "application/json")
            if tag == "vue_userif_data":
                return self.send(xml_response({
                    "OBJ_USERIF_ID": [{"IsAutoShowWizard": "0", "Timeout": "5"}],
                    "OBJ_GLOBAL_ENV": [{"OpenAndSlave": "false", "WEBTitle": "ZXSLC SR7410",
                                        "WANCTYPE": "route", "gw_lang": "ch", "Mode": "route"}],
                }), xml)
            if tag == "openvpn_data":
                return self.send(xml_response({"OBJ_OPENVPNCLIENT_ID": [
                    {"Enable": "0", "Mode": "0", "Username": "", "ConnStatus": "0"}]}), xml)
            if tag == "ddns_data":
                return self.send(xml_response({"OBJ_DDNSCLIENT_ID": [
                    {"Enable": "0", "Hostname": "", "Username": "", "Password": ""}]}), xml)
            if tag == "localnet_lan_access_lua":
                return self.send(xml_response({"OBJ_LAN_ACCESS_ID": state.lan_devices}), xml)
            if tag == TAG:
                if method == "POST":
                    return self.send(state.wol_post(form), xml)
                with state.lock:
                    rows = [dict(item) for item in state.wol]
                return self.send(xml_response({"OBJ_WOL_ID": rows}), xml)
            if tag == ACL_TAG:
                return self.send(state.acl_post(form) if method == "POST" else state.acl_get(), xml)
            return self.send(xml_response(), xml)

    return Handler


def fetch_mirror(mirror: Path, host: str) -> None:
    if mirror.exists():
        sys.exit(f"{mirror} already exists; remove it to re-fetch")
    (mirror / "jquery").mkdir(parents=True)
    ssh = subprocess.Popen(["ssh", host, f"cd {shlex.quote(ROUTER_WEB_ROOT)} && tar -cf - static"],
                           stdout=subprocess.PIPE)
    subprocess.run(["tar", "-xf", "-", "-C", str(mirror / "jquery")], stdin=ssh.stdout, check=True)
    if ssh.wait() != 0:
        sys.exit("ssh/tar from router failed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mirror", type=Path, default=DEFAULT_MIRROR)
    parser.add_argument("--fetch", action="store_true", help="mirror the router frontend first (read-only)")
    parser.add_argument("--host", default="sr7410", help="ssh host alias used by --fetch")
    parser.add_argument("--port", type=int, default=8410)
    args = parser.parse_args()

    if args.fetch:
        fetch_mirror(args.mirror, args.host)
    app_js = args.mirror / "jquery" / "static" / "js" / APP_JS
    if not app_js.is_file():
        sys.exit(f"missing {app_js}; run with --fetch first")
    build_app(app_js.read_text(encoding="utf-8"))

    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args.mirror, MockState()))
    print(f"Preview: http://127.0.0.1:{args.port}/#/app/application", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
