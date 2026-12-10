#!/bin/sh
set -eu
BASE=/Plugin/sr7410-larktun
RUN=/var/sr7410-larktun
[ "$(id -u)" = 0 ] && [ -f "$BASE/VERSION" ] && [ ! -L "$BASE" ] || exit 1
"$BASE/autostart.sh" disable
# Log out while the daemon still runs so the control server marks the node
# offline now rather than after a timeout. Best effort with a time limit: an
# offline router or unreachable server must not block the uninstall.
if [ -S "$RUN/larktund.sock" ] && [ -x "$RUN/larktun" ]; then
    "$BASE/cli.sh" logout >/dev/null 2>&1 &
    logout_pid=$!
    attempt=0
    while kill -0 "$logout_pid" 2>/dev/null && [ "$attempt" -lt 15 ]; do
        attempt=$((attempt + 1))
        sleep 1
    done
    kill "$logout_pid" 2>/dev/null || true
    wait "$logout_pid" 2>/dev/null || true
fi
"$BASE/stop.sh"
rm -rf "$BASE" "$RUN"
echo "Larktun removed, including node identity. SSH and its boot entry remain."
