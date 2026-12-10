#!/bin/sh
# Install or upgrade the shared web layer in place; started plugins keep running.
set -eu
umask 077
BASE=/Plugin/sr7410-web
RUN=/var/sr7410-web
[ "$(id -u)" = 0 ] && [ "$(uname -m)" = aarch64 ] || {
    echo "Root aarch64 shell required" >&2; exit 1;
}
for command in gzip cmp cp mv awk mount umount; do
    command -v "$command" >/dev/null || { echo "Missing command: $command" >&2; exit 1; }
done
available=$(df -k /Plugin | awk 'END {print $4}')
case "$available" in ''|*[!0-9]*) exit 1;; esac
[ "$available" -ge 3072 ] || { echo "At least 3 MiB free flash required" >&2; exit 1; }
rm -rf "$BASE.new" "$BASE.old"
mkdir -m 700 "$BASE.new"
cp -a . "$BASE.new/"
chmod 700 "$BASE.new/"*.sh
chmod 644 "$BASE.new/"*.lua "$BASE.new/"*.js
if [ -e "$BASE" ]; then
    mv "$BASE" "$BASE.old"
fi
mv "$BASE.new" "$BASE"
rm -rf "$BASE.old"
# Rebuild overlays only when plugins are started; otherwise they start it.
for marker in "$RUN/plugins/"*; do
    if [ -f "$marker" ]; then
        sh "$BASE/refresh.sh"
        break
    fi
done
echo "SR7410 web layer $(cat "$BASE/VERSION") installed"
