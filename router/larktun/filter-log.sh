#!/bin/sh
set -eu
[ "$#" -eq 1 ] || { echo "Usage: filter-log.sh logfile" >&2; exit 2; }
log=$1
while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
        *" [RATELIMIT] "*) ;;
        *) printf '%s\n' "$line" >> "$log" ;;
    esac
done
