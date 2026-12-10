"""Dependency-free app.js core patch shared by the router installer and the local preview."""
from __future__ import annotations

VPN_ANCHOR = 'name:"vpn",showSubPage:!0}'
# `a` is the webpack require function in scope of the route table.
ROUTES_HOOK = ".concat(window.SR7410_ROUTES?window.SR7410_ROUTES(a):[])"


def patch_core(source: str) -> str:
    """Let registered plugins append their routes to 应用, right after VPN.

    The core patch is the only change to the stock bundle and carries no plugin
    code, so plugins are added or removed without rebuilding it.
    """
    if "SR7410_ROUTES" in source or "SR7410_WOL" in source:
        raise ValueError("app.js is already patched")
    if source.count(VPN_ANCHOR + "]") != 1:
        raise ValueError("VPN route anchor not found exactly once; unexpected app.js build")
    return source.replace(VPN_ANCHOR + "]", VPN_ANCHOR + "]" + ROUTES_HOOK)


def assemble(loader: str, pages: dict[str, str], core: str) -> str:
    """Byte-for-byte what router/web/refresh.sh builds (pages in name order)."""
    parts = [loader]
    for name in sorted(pages):
        parts.append("\ntry{\n" + pages[name] +
                     '\n}catch(e){window.console&&console.error("sr7410-' + name + '",e)}\n')
    parts.append("\n;" + core)
    return "".join(parts)
