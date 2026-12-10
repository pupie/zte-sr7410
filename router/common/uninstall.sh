#!/bin/sh
# Shared plugin uninstall. Removes the shared web layer with the last page.
set -eu
# BusyBox here has no dirname.
case "$0" in */*) BASE=${0%/*};; *) BASE=.;; esac
BASE=$(cd "$BASE" && pwd)
NAME=${BASE##*/sr7410-}
case "$BASE" in /Plugin/sr7410-*) ;; *) exit 1;; esac
[ "$(id -u)" = 0 ] && [ -f "$BASE/VERSION" ] && [ ! -L "$BASE" ] || exit 1
sh "$BASE/autostart.sh" disable
sh "$BASE/stop.sh"
rm -rf "$BASE"
if [ -f /Plugin/sr7410-web/uninstall.sh ]; then
    sh /Plugin/sr7410-web/uninstall.sh 2>/dev/null || true
fi
echo "$NAME removed, including its saved data. SSH and its boot entry remain."
