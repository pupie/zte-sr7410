#!/bin/sh
# Shared plugin installer, run from the unpacked package directory.
# Installs /Plugin/sr7410-<NAME> or upgrades it in place, keeping the user
# data listed in plugin.conf KEEP plus the autostart flag, then starts it.
set -eu
umask 077
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = aarch64 ] || {
    echo "Root aarch64 shell required" >&2; exit 1;
}
[ -f ./plugin.conf ] && [ -f ./VERSION ] || { echo "Run from the package directory" >&2; exit 1; }
NAME='' KEEP='' NEEDS_SSH_LIBC=0 MIN_FREE_KB=1024
# shellcheck source=/dev/null
. ./plugin.conf
case "$NAME" in ssh|web|''|*[!a-z0-9]*) echo "Invalid plugin name" >&2; exit 1;; esac
BASE=/Plugin/sr7410-$NAME
if [ -f ./web/page.js ] && [ ! -f /Plugin/sr7410-web/refresh.sh ]; then
    echo "Install the shared SR7410 web layer first" >&2; exit 1
fi
if [ "$NEEDS_SSH_LIBC" = 1 ]; then
    [ -f /Plugin/sr7410-ssh/VERSION ] && [ "$(readlink /var/zsl)" = /Plugin/sr7410-ssh/lib ] || {
        echo "Install and start this repository's SSH runtime first" >&2; exit 1;
    }
fi
available=$(df -k /Plugin | awk 'END {print $4}')
case "$available" in ''|*[!0-9]*) exit 1;; esac
[ "$available" -ge "$MIN_FREE_KB" ] || { echo "Not enough free flash" >&2; exit 1; }
[ ! -L "$BASE" ] || exit 1

rm -rf "$BASE.new" "$BASE.old"
mkdir -m 700 "$BASE.new"
cp -a . "$BASE.new/"
chmod 700 "$BASE.new/"*.sh
upgrade=0
if [ -d "$BASE" ]; then
    upgrade=1
    # Older layouts had their own stop.sh; either way it removes what it started.
    if [ -f "$BASE/stop.sh" ]; then sh "$BASE/stop.sh" >/dev/null 2>&1 || true; fi
    for keep in $KEEP autostart.enabled; do
        if [ -e "$BASE/$keep" ]; then cp -p "$BASE/$keep" "$BASE.new/$keep"; fi
    done
    mv "$BASE" "$BASE.old"
fi
mv "$BASE.new" "$BASE"
rm -rf "$BASE.old"
sh "$BASE/start.sh"
if [ "$upgrade" = 1 ]; then
    echo "$NAME upgraded to $(cat "$BASE/VERSION"); saved data and autostart kept"
else
    echo "$NAME installed; autostart is not yet enabled"
fi
