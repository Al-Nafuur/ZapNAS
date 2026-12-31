#!/bin/sh
# Parts: install | update | late. Each one runs in its own namespace (network included),
# all writes go to a tmpfs. Called by tests/run_all.sh
PART=$1
SRC=$(pwd)/nasgui
ip link set lo up || exit 1
T=$(mktemp -d) && mount -t tmpfs t "$T" || exit 1
mkdir -p "$T/u/etc/init.d"; for l in 0 1 2 3 4 5 6; do mkdir -p "$T/u/etc/rc$l.d"; done
mount -t tmpfs r /run
for d in etc usr/local var/log var/lib; do
    mkdir -p "$T/u/$d" "$T/w/$d"
    mount -t overlay o -o "lowerdir=/$d,upperdir=$T/u/$d,workdir=$T/w/$d" "/$d" || exit 1
done
# "update" starts with the current code as version 0.1, or with a real older package:
#   OLD=path/to/older.update sh tests/run_all.sh
if [ "$PART" = update ]; then
    python3 -B - "$T/old" "$OLD" <<'PY' || exit 1
import json, os, sys
sys.path.insert(0, "tools")
import build_update
if sys.argv[2]:
    files = json.load(open(sys.argv[2]))["files"]
else:
    package = build_update.build()
    files = package["files"]
    files["nasgui.py"] = files["nasgui.py"].replace('VERSION = "%s"' % package["version"], 'VERSION = "0.1"')
for name, text in files.items():
    path = os.path.join(sys.argv[1], name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(text)
PY
    SRC=$T/old
fi
case $PART in
    install) printf '1\ntest-passwort\n' ;;
    *) printf '2\ntest-passwort\n' ;;
esac | busybox sh "$SRC/install.sh" || exit 1
sh /etc/init.d/nasgui status || exit 1
if [ "$PART" = install ]; then
    [ "$(stat -c %a /etc/nasgui.json)" = 600 ] && [ -L /etc/rc3.d/S95nasgui ] && [ -L /etc/rc6.d/K05nasgui ] || exit 1
    busybox sh "$SRC/install.sh" </dev/null | tee "$T/log" || exit 1
    grep -q "^Done: " "$T/log" || exit 1  # an update does not ask again and stays English
    curl -s -m 5 http://127.0.0.1:8080/api/session | grep -q '"language": "en"' || exit 1
    sh /etc/init.d/nasgui stop; rm /etc/nasgui.json
    printf '1\nkurz\n' | busybox sh "$SRC/install.sh" && exit 1  # password too short
    [ -f /etc/nasgui.json ] && exit 1                            # leaves no half-finished configuration behind
    printf '1\ntest-passwort\n' | busybox sh "$SRC/install.sh" || exit 1
    [ "$(curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/)" = 200 ] || exit 1
else
    python3 -B tests/update_flow.py "$PART" || exit 1
fi
busybox sh /usr/local/nasgui/install.sh --remove
ls -d /usr/local/nasgui* /etc/nasgui.json /etc/rc3.d/S95nasgui 2>/dev/null && exit 1
curl -s -m 5 http://127.0.0.1:8080/ >/dev/null && exit 1
echo "PART $PART OK"
