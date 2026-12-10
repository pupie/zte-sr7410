#!/bin/sh
set -eu
BASE=/Plugin/sr7410-wol
[ "$(id -u)" = 0 ] && [ -f "$BASE/VERSION" ] && [ ! -L "$BASE" ] || exit 1
"$BASE/autostart.sh" disable
"$BASE/stop.sh"
rm -rf "$BASE"
echo "WOL removed, including saved devices. SSH and its boot entry remain."
