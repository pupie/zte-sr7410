#!/bin/sh
# Rebuild the shared web overlay from the plugins that are currently started
# (/var/sr7410-web/plugins/<name>, created by each plugin's start.sh).
# Stock files are verified or copied first and never modified; with no plugin
# started every overlay is removed and the stock UI returns.
set -eu
umask 022
BASE=/Plugin/sr7410-web
RUN=/var/sr7410-web
APP=/home/httpd/public/jquery/static/js/app.6beff39.js
PAGES=/home/httpd/thinklua/page_mgr
HEARTBEAT=/home/httpd/webmodules/modules/heartbeat_lua.lua
MODIFIER=srp_table_modifier.lua

[ "$(id -u)" = 0 ] && [ -f "$BASE/VERSION" ] || { echo "SR7410 web layer missing" >&2; exit 1; }

# mountinfo field 4 is the source inside its filesystem: our overlays come
# from the /var tmpfs, so it starts with /sr7410-web/. Field 5 is the target.
ours() {
    awk -v t="$1" '$5 == t && index($4, "/sr7410-web/") == 1 { f = 1 } END { exit !f }' /proc/self/mountinfo
}
mounted() {
    awk -v t="$1" '$5 == t { f = 1 } END { exit !f }' /proc/self/mountinfo
}
detach() {
    if ours "$1"; then
        umount "$1" 2>/dev/null || umount -l "$1"
    fi
}

mkdir -p "$RUN/plugins"
# Plugins start in parallel at boot; wait for each other instead of failing.
waited=0
until mkdir "$RUN/lock" 2>/dev/null; do
    waited=$((waited + 1))
    [ "$waited" -lt 60 ] || { echo "Web layer busy or stale lock $RUN/lock" >&2; exit 1; }
    sleep 1
done
trap 'rmdir "$RUN/lock"' EXIT

plugins=
for marker in "$RUN/plugins/"*; do
    [ -f "$marker" ] || continue
    name=${marker##*/}
    case "$name" in ''|*[!a-z0-9]*) continue;; esac
    [ -f "/Plugin/sr7410-$name/web/page.js" ] || continue
    plugins="$plugins $name"
done

if [ -z "$plugins" ]; then
    rm -f "$RUN/active"
    : > "$RUN/endpoints"
    for target in "$HEARTBEAT" "$APP" "$PAGES"; do detach "$target"; done
    rm -rf "$RUN/app.js" "$RUN/page_mgr" "$RUN/heartbeat_lua.lua" "$RUN/heartbeat_lua.stock"
    echo "No SR7410 web plugin started; stock UI restored"
    exit 0
fi

for target in "$APP" "$PAGES" "$HEARTBEAT"; do
    if mounted "$target" && ! ours "$target"; then
        echo "$target is overlaid by something else (older WOL install?); stop it first" >&2
        exit 1
    fi
done

# A broken plugin page must not take the whole UI down with it.
{
    cat "$BASE/loader.js"
    for name in $plugins; do
        printf '\ntry{\n'
        cat "/Plugin/sr7410-$name/web/page.js"
        printf '\n}catch(e){window.console&&console.error("sr7410-%s",e)}\n' "$name"
    done
    printf '\n;'
    gzip -dc "$BASE/app.core.js.gz"
} > "$RUN/app.js.new"
chmod 644 "$RUN/app.js.new"

if ours "$APP"; then
    # Rewrite in place: the bind mount follows the inode, not the name.
    cat "$RUN/app.js.new" > "$RUN/app.js"
    rm -f "$RUN/app.js.new"
else
    gzip -dc "$BASE/app.stock.js.gz" > "$RUN/app.stock.js"
    if ! cmp -s "$RUN/app.stock.js" "$APP"; then
        rm -f "$RUN/app.stock.js" "$RUN/app.js.new"
        echo "Stock app.js differs from the verified version; firmware changed?" >&2
        exit 1
    fi
    rm -f "$RUN/app.stock.js"
    mv "$RUN/app.js.new" "$RUN/app.js"
    mount -o bind "$RUN/app.js" "$APP"
fi

for name in $plugins; do
    if [ -f "/Plugin/sr7410-$name/web/data.lua" ]; then
        printf 'sr7410_%s_data /Plugin/sr7410-%s/web/data.lua\n' "$name" "$name"
    fi
done > "$RUN/endpoints.new"
mv "$RUN/endpoints.new" "$RUN/endpoints"

if ours "$PAGES"; then
    cat "$BASE/$MODIFIER" > "$RUN/page_mgr/$MODIFIER"
else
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
# syncs the endpoints at runtime, then runs the stock heartbeat copy.
if ours "$HEARTBEAT"; then
    cat "$BASE/heartbeat_wrapper.lua" > "$RUN/heartbeat_lua.lua"
else
    cp "$HEARTBEAT" "$RUN/heartbeat_lua.stock"
    cp "$BASE/heartbeat_wrapper.lua" "$RUN/heartbeat_lua.lua"
    chmod 644 "$RUN/heartbeat_lua.stock" "$RUN/heartbeat_lua.lua"
    mount -o bind "$RUN/heartbeat_lua.lua" "$HEARTBEAT"
fi
touch "$RUN/active"
echo "SR7410 web plugins active:$plugins"
