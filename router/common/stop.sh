#!/bin/sh
# Shared plugin stop: remove the page from the web layer, then the service.
set -eu
# BusyBox here has no dirname.
case "$0" in */*) BASE=${0%/*};; *) BASE=.;; esac
BASE=$(cd "$BASE" && pwd)
NAME=${BASE##*/sr7410-}
WEB=/Plugin/sr7410-web
if [ -f "/var/sr7410-web/plugins/$NAME" ]; then
    rm -f "/var/sr7410-web/plugins/$NAME"
    if [ -f "$WEB/refresh.sh" ]; then sh "$WEB/refresh.sh"; fi
fi
if [ -f "$BASE/service.sh" ]; then
    sh "$BASE/service.sh" stop
fi
echo "$NAME stopped"
