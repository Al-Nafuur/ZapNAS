#!/bin/sh
# Runs all tests in parallel. Call it from the project folder: sh tests/run_all.sh
L=$(mktemp -d)
timeout 60 python3 -B tests/test_nasgui.py >"$L/backend" 2>&1 &
for p in install update late; do
    timeout 110 unshare -rmpfn --mount-proc sh tests/test_install.sh $p >"$L/$p" 2>&1 &
done
wait
rc=0
grep -E '^(Ran|OK|FAILED|FAIL:|ERROR:)' "$L/backend"; grep -q '^OK' "$L/backend" || { rc=1; tail -40 "$L/backend"; }
for p in install update late; do
    tail -1 "$L/$p" | grep "PART $p OK" || { rc=1; echo "FAILED in $p:"; tail -25 "$L/$p"; }
done
grep -hE "after [0-9]+ s$|^Display|^installed" "$L/update" "$L/late" | cut -c1-160
rm -rf "$L"
exit $rc
