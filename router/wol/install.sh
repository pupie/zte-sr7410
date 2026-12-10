#!/bin/sh
set -eu
umask 077
BASE=/Plugin/sr7410-wol
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = aarch64 ] || {
    echo "Root aarch64 shell required" >&2; exit 1;
}
[ ! -e "$BASE" ] && [ ! -L "$BASE" ] || {
    echo "An existing WOL installation was found; uninstall it first" >&2; exit 1;
}
# etherwake reuses the dedicated libc of this repository's SSH runtime.
[ -f /Plugin/sr7410-ssh/VERSION ] && [ "$(readlink /var/zsl)" = /Plugin/sr7410-ssh/lib ] || {
    echo "Install and start this repository's SSH runtime first" >&2; exit 1;
}
for command in gzip cmp cp mv awk mount umount readlink; do
    command -v "$command" >/dev/null || { echo "Missing command: $command" >&2; exit 1; }
done
available=$(df -k /Plugin | awk 'END {print $4}')
case "$available" in ''|*[!0-9]*) exit 1;; esac
[ "$available" -ge 4096 ] || { echo "At least 4 MiB free flash required" >&2; exit 1; }
mkdir -m 700 "$BASE"
cp -a . "$BASE/"
chmod 700 "$BASE/"*.sh "$BASE/sbin/etherwake"
chmod 644 "$BASE/"*.lua
"$BASE/start.sh"
echo "WOL installed; autostart is not yet enabled"
