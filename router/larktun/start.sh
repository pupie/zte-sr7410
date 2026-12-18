#!/bin/sh
set -eu
umask 077
BASE=/Plugin/sr7410-larktun
RUN=/var/sr7410-larktun
mkdir -p "$RUN"
chmod 700 "$BASE" "$RUN"
if [ -f "$RUN/larktund.pid" ]; then
    pid=$(cat "$RUN/larktund.pid")
    case "$pid" in ''|*[!0-9]*) echo "Invalid PID file" >&2; exit 1;; esac
    if kill -0 "$pid" 2>/dev/null; then
        tr '\000' ' ' < "/proc/$pid/cmdline" | grep -Fq "$RUN/larktund" || {
            echo "PID belongs to another process" >&2; exit 1;
        }
        exit 0
    fi
    rm -f "$RUN/larktund.pid"
fi
mkdir "$RUN/start.lock" 2>/dev/null || {
    echo "Startup already running or stale start.lock exists" >&2; exit 1;
}
trap 'rmdir "$RUN/start.lock"' EXIT
# shellcheck source=/dev/null
. "$BASE/sizes.conf"
unpack_binary() {
    name=$1
    expected=$2
    if [ ! -x "$RUN/$name" ]; then
        gzip -dc "$BASE/$name.gz" > "$RUN/$name.new"
        [ "$(wc -c < "$RUN/$name.new")" -eq "$expected" ] || {
            rm -f "$RUN/$name.new"; echo "Unexpected binary size" >&2; exit 1;
        }
        chmod 700 "$RUN/$name.new"
        mv "$RUN/$name.new" "$RUN/$name"
    fi
}
unpack_binary larktun "$LARKTUN_BYTES"
unpack_binary larktund "$LARKTUND_BYTES"
export SSL_CERT_FILE="$BASE/ca-certificates.crt"
export TS_LOGS_DIR="$RUN"
export GOMEMLIMIT=128MiB
# Keep logs across a manual restart. The filter opens the file in append mode
# for each line, so the watcher can rotate it without a stale write offset.
: >> "$RUN/daemon.log"
# Node identity stays in the flash state file. --statedir must be explicit:
# otherwise larktund logs "network-lock unavailable; no state directory" every
# few seconds. It holds only network-lock, certificate and Taildrop data, none
# of which this setup uses, so it lives in RAM and never writes to flash.
mkdir -p "$RUN/state"
chmod 700 "$RUN/state"
(
    "$RUN/larktund" --tun=userspace-networking --state="$BASE/larktund.state" \
        --statedir="$RUN/state" \
        --socket="$RUN/larktund.sock" --port=41641 \
        </dev/null 2>&1 &
    pid=$!
    echo "$pid" > "$RUN/larktund.pid"
    wait "$pid"
) | "$BASE/filter-log.sh" "$RUN/daemon.log" >> "$RUN/daemon.log" 2>&1 &
log_filter_pid=$!
attempt=0
until [ -s "$RUN/larktund.pid" ]; do
    kill -0 "$log_filter_pid" 2>/dev/null || {
        echo "Daemon logger stopped unexpectedly" >&2; exit 1;
    }
    attempt=$((attempt + 1))
    [ "$attempt" -lt 10 ] || { echo "Daemon PID not ready" >&2; exit 1; }
    sleep 1
done
pid=$(cat "$RUN/larktund.pid")
attempt=0
until [ -S "$RUN/larktund.sock" ]; do
    kill -0 "$pid" || { echo "Daemon failed; inspect /var/sr7410-larktun/daemon.log" >&2; exit 1; }
    attempt=$((attempt + 1))
    [ "$attempt" -lt 30 ] || { echo "Daemon socket not ready" >&2; exit 1; }
    sleep 1
done

# /var is a small RAM tmpfs shared with stock services; the daemon log grows
# by megabytes per day. Keep at most LOG_LIMIT current plus one previous copy.
# The watcher exits with the daemon it was started for.
LOG_LIMIT=1048576
(
    while sleep 60; do
        tr '\000' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -Fq "$RUN/larktund" || exit 0
        if [ "$(wc -c < "$RUN/daemon.log")" -gt "$LOG_LIMIT" ]; then
            cp "$RUN/daemon.log" "$RUN/daemon.log.1"
            : > "$RUN/daemon.log"
        fi
    done
) </dev/null >/dev/null 2>&1 &
