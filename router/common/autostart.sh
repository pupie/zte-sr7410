#!/bin/sh
# Shared by every /Plugin/sr7410-<name> tool: toggles its own autostart flag.
# The shared boot hook (owned by the SSH runtime) starts every flagged tool,
# so enabling only refreshes that bundle when it still carries an older hook.
set -eu
umask 077
case "$0" in */*) BASE=${0%/*};; *) BASE=.;; esac
BASE=$(cd "$BASE" && pwd)
NAME=${BASE##*/sr7410-}
SSH_BASE=/Plugin/sr7410-ssh
OVERRIDE=/Plugin/apps/dlspeed_rt.tar.gz
STATE="$SSH_BASE/boot-created.tar.gz"
LOOP='for flag in /Plugin/sr7410-*/autostart.enabled'
case "$BASE" in /Plugin/sr7410-*) ;; *) echo "Unexpected location $BASE" >&2; exit 1;; esac
case "$NAME" in ssh|''|*[!a-z0-9]*) echo "Unexpected tool name" >&2; exit 1;; esac
action=status
[ "$#" -eq 0 ] || action=$1

hook_has_loop() {
    gzip -dc "$1" 2>/dev/null | tar -xOf - dlspeed_rt/dlspeed_monitor.sh 2>/dev/null | grep -Fq "$LOOP"
}

case "$action" in
enable)
    [ "$#" -eq 2 ] || { echo "Use the host tool's enable-autostart" >&2; exit 1; }
    source_dir=$2
    case "$source_dir" in /var/sr7410-*-setup-*) ;; *) exit 1;; esac
    [ -f "$BASE/VERSION" ] && [ -f "$SSH_BASE/autostart.enabled" ] || {
        echo "Enable SSH autostart first" >&2; exit 1;
    }
    if [ ! -f "$OVERRIDE" ] || [ -L "$OVERRIDE" ] ||
        [ ! -f "$STATE" ] || [ -L "$STATE" ] ||
        ! cmp -s "$OVERRIDE" "$STATE" ||
        ! cmp -s "$OVERRIDE" "$source_dir/previous.tar.gz"; then
        echo "Boot bundle is not owned or changed after host validation" >&2
        exit 1
    fi
    cmp -s /etc/dlspeed_rt.tar.gz "$source_dir/stock.tar.gz" || {
        echo "Stock component changed after host validation" >&2; exit 1;
    }
    # Already the current shared entry: avoid a flash rewrite.
    if ! cmp -s "$OVERRIDE" "$source_dir/override.tar.gz"; then
        free=$(df -k /Plugin | awk 'END {print $4}')
        [ "$free" -ge 3072 ] || { echo "3 MiB free flash needed to refresh boot bundle" >&2; exit 1; }
        [ ! -e "$STATE.new" ] && [ ! -L "$STATE.new" ] &&
            [ ! -e "$OVERRIDE.new" ] && [ ! -L "$OVERRIDE.new" ] || exit 1
        cp "$source_dir/override.tar.gz" "$STATE.new"
        cp "$source_dir/override.tar.gz" "$OVERRIDE.new"
        chmod 600 "$STATE.new" "$OVERRIDE.new"
        mv "$STATE.new" "$STATE"
        mv "$OVERRIDE.new" "$OVERRIDE"
    fi
    touch "$BASE/autostart.enabled"
    echo "$NAME autostart enabled through shared SSH boot entry"
    ;;
disable)
    rm -f "$BASE/autostart.enabled"
    echo "$NAME autostart disabled; SSH entry retained"
    ;;
status)
    if [ -f "$BASE/autostart.enabled" ] && [ -f "$SSH_BASE/autostart.enabled" ] &&
        [ -f "$OVERRIDE" ] && cmp -s "$OVERRIDE" "$STATE" && hook_has_loop "$OVERRIDE"; then
        echo "$NAME autostart enabled (reboot verification required)"
    else
        echo "$NAME autostart disabled or shared SSH entry unavailable"
    fi
    ;;
*) echo "Usage: autostart.sh enable|disable|status" >&2; exit 2;;
esac
