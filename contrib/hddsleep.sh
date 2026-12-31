#!/bin/sh
# Puts one disk into standby once it has been idle for TIMEOUT seconds.
# ZapNAS reads DISK and rewrites the TIMEOUT line, so keep both at the start of a line.
DISK=sda
TIMEOUT=600   # seconds until spindown (10 minutes)
INTERVAL=15   # seconds between two checks

last=
idle=0
while :; do
    # sectors read and written since boot
    now=$(awk -v disk="$DISK" '$3 == disk { print $6, $10 }' /proc/diskstats)
    if [ "$now" = "$last" ]; then
        idle=$((idle + INTERVAL))
    else
        last=$now
        idle=0
    fi
    if [ "$idle" -ge "$TIMEOUT" ]; then
        hdparm -y "/dev/$DISK"
        idle=0
    fi
    sleep "$INTERVAL"
done
