"""Dependency-free app.js patch shared by the router installer and local preview."""
from __future__ import annotations

VPN_ANCHOR = 'name:"vpn",showSubPage:!0}'
WOL_ROUTE = (
    '{title:"网络唤醒",component:function(){return a.e(0).then(function()'
    '{return window.SR7410_WOL(a)})},name:"wol",showSubPage:!0}'
)


def patch_app_js(source: str, wol_js: str) -> str:
    """Prepend the page component and add its route right after VPN in 应用."""
    if WOL_ROUTE in source or "window.SR7410_WOL" in source:
        raise ValueError("app.js is already patched")
    if source.count(VPN_ANCHOR) != 1:
        raise ValueError("VPN route anchor not found exactly once; unexpected app.js build")
    return wol_js.rstrip() + "\n;" + source.replace(VPN_ANCHOR, VPN_ANCHOR + "," + WOL_ROUTE)
