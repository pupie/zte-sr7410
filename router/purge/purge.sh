#!/bin/sh
# Remove everything this repository ever placed on the router, in one pass.
#
# Discovery is by naming convention, so future tools need no change here as
# long as they follow it:
#   - persistent files live in /Plugin/sr7410-<name>/
#   - RAM files, logs and staging live in /var/sr7410-<name>*
#   - overlays are bind mounts whose source is under /var/sr7410-*
#   - processes are binaries or shell scripts under those directories
#   - boot integration only adds a flag-guarded block to the shared boot entry
# Anything outside the convention goes in an optional
# /Plugin/sr7410-<name>/purge-hook.sh, run first (DRY_RUN is exported).
#
# Self-contained on purpose: it also cleans partial or post-factory-reset
# leftovers where the per-tool uninstall scripts may be missing or refuse.
# A boot bundle placed by other software is never removed.
#
# The session may run over Larktun, so processes are stopped last and
# hang-ups are ignored; the log stays in RAM until reboot.
set -u
umask 077
DRY_RUN=${DRY_RUN:-0}
export DRY_RUN
PREFIX=sr7410-
LOG=/var/sr7410-purge.log
OVERRIDE=/Plugin/apps/dlspeed_rt.tar.gz
SSH_STATE=/Plugin/sr7410-ssh/boot-created.tar.gz
STOCK=/etc/dlspeed_rt.tar.gz
MONITOR=/Plugin/dlspeed_rt/dlspeed_monitor.sh
MARKER="SR7410 SSH AUTOSTART"
trap '' HUP PIPE

say() {
    printf '%s\n' "$*" >> "$LOG" 2>/dev/null
    printf '%s\n' "$*" 2>/dev/null || true
}
act() {
    if [ "$DRY_RUN" = 1 ]; then
        say "  would: $*"
    else
        say "  $*"
        "$@" 2>/dev/null || say "    (failed: $*)"
    fi
}
ours() {
    case "$1" in /Plugin/"$PREFIX"*|/var/"$PREFIX"*) return 0;; esac
    return 1
}
purge_self() {
    case "$1" in /var/sr7410-purge*) return 0;; esac
    return 1
}
unmount() {
    if [ "$DRY_RUN" = 1 ]; then
        say "  would: umount $1"
    elif umount "$1" 2>/dev/null || umount -l "$1" 2>/dev/null; then
        say "  umount $1"
    else
        say "    (failed: umount $1)"
    fi
}

[ "$(id -u)" = 0 ] || { echo "Root shell required" >&2; exit 1; }
: > "$LOG" 2>/dev/null || true
[ "$DRY_RUN" = 1 ] && say "DRY RUN: nothing will be changed"

say "[1/6] Tool-specific purge hooks"
found=0
for hook in /Plugin/"$PREFIX"*/purge-hook.sh; do
    [ -f "$hook" ] || continue
    found=1
    say "  run $hook"
    sh "$hook" >> "$LOG" 2>&1 || say "    (hook failed: $hook)"
done
[ "$found" = 1 ] || say "  none"

say "[2/6] Overlays (bind mounts sourced from /var/$PREFIX*)"
# mountinfo field 4 is the source path inside its filesystem, field 5 the
# mount point; our overlays come from the /var tmpfs, so field 4 starts with
# /sr7410-. mountinfo lists parents first, so reverse order unmounts nested
# mounts before their parents (the firmware has no sort).
mounts=$(awk -v p="/$PREFIX" '$9 == "tmpfs" && index($4, p) == 1 { m[++n] = $5 }
    END { for (i = n; i > 0; i--) print m[i] }' /proc/self/mountinfo 2>/dev/null)
if [ -n "$mounts" ]; then
    for target in $mounts; do unmount "$target"; done
else
    say "  none"
fi

say "[3/6] Shared boot entry (/Plugin/apps/dlspeed_rt.tar.gz)"
if [ -f "$OVERRIDE" ] && [ ! -L "$OVERRIDE" ]; then
    if { [ -f "$SSH_STATE" ] && cmp -s "$OVERRIDE" "$SSH_STATE"; } ||
        gzip -dc "$OVERRIDE" 2>/dev/null | tar -xOf - dlspeed_rt/dlspeed_monitor.sh 2>/dev/null |
        grep -Fq "$MARKER"; then
        act rm -f "$OVERRIDE"
    else
        say "  kept: override belongs to other software"
    fi
else
    say "  none present"
fi
# The copy extracted at boot still carries the hook until the next boot.
if [ -f "$MONITOR" ] && grep -Fq "$MARKER" "$MONITOR" && [ -f "$STOCK" ]; then
    if [ "$DRY_RUN" = 1 ]; then
        say "  would: restore stock dlspeed_monitor.sh from $STOCK"
    elif gzip -dc "$STOCK" | tar -xf - -C /Plugin dlspeed_rt/dlspeed_monitor.sh 2>/dev/null; then
        say "  restored stock dlspeed_monitor.sh"
    else
        say "    (failed to restore monitor)"
    fi
fi

say "[4/6] Persistent files: programs, keys, node identities, saved data"
found=0
for directory in /Plugin/"$PREFIX"*; do
    [ -e "$directory" ] || [ -L "$directory" ] || continue
    found=1
    act rm -rf "$directory"
done
[ "$found" = 1 ] || say "  none"

say "[5/6] RAM links and leftovers"
for link in /var/*; do
    [ -L "$link" ] || continue
    if ours "$(readlink "$link")"; then
        act rm -f "$link"
    fi
done
# Fixed short names baked into the SSH runtime by equal-length relocation.
[ -L /var/zse ] && [ "$(readlink /var/zse)" = /etc ] && act rm -f /var/zse
[ -L /var/ptmx ] && [ "$(readlink /var/ptmx)" = /var/pts/ptmx ] && act rm -f /var/ptmx

say "[6/6] Stopping processes (the connection may drop now)"
if [ "$DRY_RUN" = 1 ]; then
    say "DRY RUN COMPLETE"
else
    say "PURGE COMPLETE: reboot or factory-reset to clear the remaining RAM state"
fi
# A process is ours when its binary lives under our directories, or when it
# is a shell running a script from there. Other command lines that merely
# mention the paths (including this purge and its caller) are left alone.
for proc in /proc/[0-9]*; do
    pid=${proc#/proc/}
    [ "$pid" = "$$" ] && continue
    exe=$(readlink "$proc/exe" 2>/dev/null) || continue
    script=$(tr '\000' '\n' < "$proc/cmdline" 2>/dev/null | sed -n 2p)
    if ours "$exe" || { case "$exe" in */busybox|*/sh) ours "$script";; *) false;; esac; } &&
        ! purge_self "$script"; then
        act kill "$pid"
    fi
done
# Unlinked binaries keep running until killed; their directories go last.
sleep 2
for path in /var/"$PREFIX"*; do
    [ -e "$path" ] || [ -L "$path" ] || continue
    purge_self "$path" && continue
    act rm -rf "$path"
done
[ "$DRY_RUN" = 1 ] || rm -f "$0"
exit 0
