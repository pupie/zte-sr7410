#!/bin/sh
# Remove every SR7410 web overlay at once; the stock files reappear immediately.
# Plugins stay installed; their start.sh brings their pages back.
set -eu
RUN=/var/sr7410-web
APP=/home/httpd/public/jquery/static/js/app.6beff39.js
PAGES=/home/httpd/thinklua/page_mgr
HEARTBEAT=/home/httpd/webmodules/modules/heartbeat_lua.lua

ours() {
    awk -v t="$1" '$5 == t && index($4, "/sr7410-web/") == 1 { f = 1 } END { exit !f }' /proc/self/mountinfo
}
rm -f "$RUN/active"
for target in "$HEARTBEAT" "$APP" "$PAGES"; do
    if ours "$target"; then
        umount "$target" 2>/dev/null || umount -l "$target"
    fi
done
rm -rf "$RUN"
echo "SR7410 web overlays removed; stock UI restored"
