#!/bin/sh
# Called by the one-pass purge before it deletes files and stops processes:
# firewall rules live outside the sr7410-* naming convention.
set -u
if [ "${DRY_RUN:-0}" = 1 ]; then
    echo "  would: remove iptables/ip6tables chain sr7410_macacl and stop its watchdog"
    exit 0
fi
rm -f /var/sr7410-macacl/running
for ipt in iptables ip6tables; do
    for chain in sr7410_macacl sr7410_macacl_new; do
        while "$ipt" -D FORWARD -i br0 ! -o br0 -j "$chain" 2>/dev/null; do :; done
        "$ipt" -F "$chain" 2>/dev/null
        "$ipt" -X "$chain" 2>/dev/null
    done
done
echo "  removed MAC access control rules"
