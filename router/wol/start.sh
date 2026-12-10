#!/bin/sh
# Overlay the WOL page onto the read-only stock web UI with RAM bind mounts.
# Stock files are verified or copied first and never modified.
set -eu
umask 022
BASE=/Plugin/sr7410-wol
RUN=/var/sr7410-wol
APP=/home/httpd/public/jquery/static/js/app.6beff39.js
PAGES=/home/httpd/thinklua/page_mgr
HEARTBEAT=/home/httpd/webmodules/modules/heartbeat_lua.lua
MODIFIER=srp_table_modifier.lua

[ "$(id -u)" = 0 ] && [ -f "$BASE/VERSION" ] || { echo "WOL runtime missing" >&2; exit 1; }
mounted() {
    awk -v target="$1" '$2 == target { found = 1 } END { exit !found }' /proc/mounts
}
mkdir -p "$RUN"
mkdir "$RUN/start.lock" 2>/dev/null || {
    echo "Startup already running or stale $RUN/start.lock exists" >&2; exit 1;
}
trap 'rmdir "$RUN/start.lock"' EXIT

if ! mounted "$APP"; then
    gzip -dc "$BASE/app.stock.js.gz" > "$RUN/app.stock.js"
    if ! cmp -s "$RUN/app.stock.js" "$APP"; then
        rm -f "$RUN/app.stock.js"
        echo "Stock app.js differs from the verified version; firmware changed?" >&2
        exit 1
    fi
    rm -f "$RUN/app.stock.js"
    gzip -dc "$BASE/app.patched.js.gz" > "$RUN/app.js.new"
    chmod 644 "$RUN/app.js.new"
    mv "$RUN/app.js.new" "$RUN/app.js"
    mount -o bind "$RUN/app.js" "$APP"
fi

if ! mounted "$PAGES"; then
    [ ! -e "$PAGES/$MODIFIER" ] || {
        echo "Firmware already provides $MODIFIER; refusing to shadow it" >&2; exit 1;
    }
    rm -rf "$RUN/page_mgr.new" "$RUN/page_mgr"
    cp -a "$PAGES" "$RUN/page_mgr.new"
    cp "$BASE/$MODIFIER" "$RUN/page_mgr.new/$MODIFIER"
    chmod 755 "$RUN/page_mgr.new"
    chmod 644 "$RUN/page_mgr.new/$MODIFIER"
    mv "$RUN/page_mgr.new" "$RUN/page_mgr"
    mount -o bind "$RUN/page_mgr" "$PAGES"
fi

# httpd keeps a single Lua state, so a table loaded before this overlay never
# reads the modifier. The wrapped heartbeat (polled by the logged-in UI)
# registers the endpoint at runtime, then runs the stock heartbeat copy.
if ! mounted "$HEARTBEAT"; then
    cp "$HEARTBEAT" "$RUN/heartbeat_lua.stock"
    cp "$BASE/heartbeat_wrapper.lua" "$RUN/heartbeat_lua.lua"
    chmod 644 "$RUN/heartbeat_lua.stock" "$RUN/heartbeat_lua.lua"
    mount -o bind "$RUN/heartbeat_lua.lua" "$HEARTBEAT"
fi
touch "$RUN/active"
echo "WOL web page active"
