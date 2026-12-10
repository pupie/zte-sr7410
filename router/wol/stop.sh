#!/bin/sh
# Remove only this tool's bind mounts; the stock files reappear immediately.
set -eu
RUN=/var/sr7410-wol
APP=/home/httpd/public/jquery/static/js/app.6beff39.js
PAGES=/home/httpd/thinklua/page_mgr
HEARTBEAT=/home/httpd/webmodules/modules/heartbeat_lua.lua

owned_mount() {
    awk -v target="$1" '$2 == target && $3 == "tmpfs" { found = 1 } END { exit !found }' /proc/mounts
}
rm -f "$RUN/active"
for target in "$HEARTBEAT" "$APP" "$PAGES"; do
    if owned_mount "$target"; then
        umount "$target" 2>/dev/null || umount -l "$target"
    fi
done
rm -rf "$RUN"
echo "WOL web page removed; stock UI restored"
