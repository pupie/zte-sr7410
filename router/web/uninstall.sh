#!/bin/sh
# Remove the shared web layer once no installed plugin needs it.
set -eu
BASE=/Plugin/sr7410-web
[ "$(id -u)" = 0 ] && [ -f "$BASE/VERSION" ] && [ ! -L "$BASE" ] || exit 1
for page in /Plugin/sr7410-*/web/page.js; do
    if [ -f "$page" ]; then
        echo "Still used by ${page%/web/page.js}; uninstall that tool first" >&2
        exit 1
    fi
done
sh "$BASE/stop.sh"
rm -rf "$BASE"
echo "SR7410 web layer removed"
