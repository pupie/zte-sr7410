#!/bin/sh
# Internet access control by source MAC for every LAN device (wired and
# wireless share br0). Only LAN -> WAN forwarding is filtered: LAN traffic,
# DHCP/DNS and the router's own pages (INPUT) are never affected.
#
#   service.sh start   apply rules and start the watchdog
#   service.sh stop    stop the watchdog and remove every rule
#   service.sh apply   rebuild rules from acl.conf + rules.db (called by the page)
#   service.sh status  print the applied mode
set -eu
umask 077
BASE=/Plugin/sr7410-macacl
RUN=/var/sr7410-macacl
CHAIN=sr7410_macacl
CONF="$BASE/acl.conf"
DB="$BASE/rules.db"
FFE=/proc/zte/sys/ffe/cmd
TAB=$(printf '\t')
# Word-split on purpose wherever it is used unquoted.
JUMP="-i br0 ! -o br0 -j"

mode() {
    value=off
    if [ -f "$CONF" ]; then
        value=$(sed -n 's/^mode=//p' "$CONF")
    fi
    case "$value" in black|white) echo "$value";; *) echo off;; esac
}

macs() {
    [ -f "$DB" ] || return 0
    while IFS=$TAB read -r _ list mac _; do
        [ "$list" = "$1" ] || continue
        case "$mac" in
        [0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F]:[0-9A-F][0-9A-F])
            echo "$mac";;
        esac
    done < "$DB"
}

lock() {
    mkdir -p "$RUN"
    waited=0
    until mkdir "$RUN/lock" 2>/dev/null; do
        waited=$((waited + 1))
        [ "$waited" -lt 30 ] || { echo "Busy or stale lock $RUN/lock" >&2; exit 1; }
        sleep 1
    done
    trap 'rmdir "$RUN/lock"' EXIT
}

# shellcheck disable=SC2086
drop_chain() {
    while "$1" -D FORWARD $JUMP "$2" 2>/dev/null; do :; done
    "$1" -F "$2" 2>/dev/null || true
    "$1" -X "$2" 2>/dev/null || true
}

# Build the new chain beside the live one, then swap the jump, so devices
# never get an unfiltered moment (important in whitelist mode).
build() {
    ipt=$1
    current=$2
    new=${CHAIN}_new
    drop_chain "$ipt" "$new"
    "$ipt" -N "$new"
    if [ "$current" = black ]; then
        for mac in $(macs black); do
            "$ipt" -A "$new" -m mac --mac-source "$mac" -j REJECT
        done
    else
        for mac in $(macs white); do
            "$ipt" -A "$new" -m mac --mac-source "$mac" -j RETURN
        done
        "$ipt" -A "$new" -j REJECT
    fi
    # shellcheck disable=SC2086
    "$ipt" -I FORWARD 1 $JUMP "$new"
    drop_chain "$ipt" "$CHAIN"
    "$ipt" -E "$new" "$CHAIN"
}

# Offloaded (hardware fast path) flows bypass netfilter; flushing them makes
# established connections of newly blocked devices hit the rules at once.
flush_offload() {
    if [ -w "$FFE" ]; then echo "del flows" > "$FFE" 2>/dev/null || true; fi
}

apply() {
    current=$(mode)
    if [ "$current" = off ]; then
        drop_chain iptables "$CHAIN"
        drop_chain ip6tables "$CHAIN"
    else
        build iptables "$current"
        build ip6tables "$current"
    fi
    echo "$current" > "$RUN/applied"
    flush_offload
}

# The firmware rebuilds FORWARD when WAN or firewall settings change; keep
# our jump in front of the stock chains.
in_place() {
    for ipt in iptables ip6tables; do
        [ "$("$ipt" -S FORWARD 2>/dev/null | sed -n 2p)" = "-A FORWARD $JUMP $CHAIN" ] || return 1
    done
}

watch() {
    echo $$ > "$RUN/watch.pid"
    while sleep 15; do
        [ -f "$RUN/running" ] || exit 0
        [ "$(cat "$RUN/watch.pid" 2>/dev/null)" = $$ ] || exit 0
        [ "$(mode)" != off ] || continue
        in_place || sh "$BASE/service.sh" apply >/dev/null 2>&1 || true
    done
}

stop_watch() {
    rm -f "$RUN/running"
    pid=$(cat "$RUN/watch.pid" 2>/dev/null || true)
    case "$pid" in
    ''|*[!0-9]*) ;;
    *)
        if tr '\000' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -Fq "$BASE/service.sh watch"; then
            kill "$pid" 2>/dev/null || true
        fi;;
    esac
    rm -f "$RUN/watch.pid"
}

[ "$(id -u)" = 0 ] || { echo "Root required" >&2; exit 1; }
case "${1:-}" in
start)
    lock
    apply
    stop_watch
    touch "$RUN/running"
    sh "$BASE/service.sh" watch </dev/null >/dev/null 2>&1 &
    echo "MAC access control: $(cat "$RUN/applied")"
    ;;
apply)
    lock
    apply
    echo "MAC access control: $(cat "$RUN/applied")"
    ;;
watch)
    watch
    ;;
stop)
    lock
    stop_watch
    drop_chain iptables "$CHAIN"
    drop_chain ip6tables "$CHAIN"
    drop_chain iptables "${CHAIN}_new"
    drop_chain ip6tables "${CHAIN}_new"
    rm -f "$RUN/applied"
    echo "MAC access control rules removed"
    ;;
status)
    if [ -f "$RUN/applied" ] && [ -f "$RUN/running" ]; then
        echo "MAC access control: $(cat "$RUN/applied")"
    else
        echo "MAC access control: stopped"
    fi
    ;;
*) echo "Usage: service.sh start|stop|apply|status" >&2; exit 2;;
esac
