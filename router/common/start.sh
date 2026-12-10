#!/bin/sh
# Shared plugin start: the optional service, then the page in the web layer.
set -eu
# BusyBox here has no dirname.
case "$0" in */*) BASE=${0%/*};; *) BASE=.;; esac
BASE=$(cd "$BASE" && pwd)
NAME=${BASE##*/sr7410-}
WEB=/Plugin/sr7410-web
[ "$(id -u)" = 0 ] && [ -f "$BASE/VERSION" ] || { echo "$NAME runtime missing" >&2; exit 1; }
if [ -f "$BASE/service.sh" ]; then
    sh "$BASE/service.sh" start
fi
if [ -f "$BASE/web/page.js" ]; then
    [ -f "$WEB/refresh.sh" ] || { echo "SR7410 web layer missing" >&2; exit 1; }
    mkdir -p /var/sr7410-web/plugins
    touch "/var/sr7410-web/plugins/$NAME"
    sh "$WEB/refresh.sh"
fi
echo "$NAME started"
