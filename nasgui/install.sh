#!/bin/sh
# Run on the box:
#   sh install.sh             install or update
#   sh install.sh --remove    uninstall
SRC=$(cd "$(dirname "$0")" && pwd)
DEST=/usr/local/nasgui
INIT=/etc/init.d/nasgui
CONF=/etc/nasgui.json

L=de
if [ -f "$CONF" ]; then
    grep -q '"language": "en"' "$CONF" && L=en
elif [ "$1" != "--remove" ]; then
    printf 'Language / Sprache: [1] English  [2] Deutsch: '
    read -r answer
    case "$answer" in 2|de|DE|Deutsch|deutsch) L=de ;; *) L=en ;; esac
fi
m() { if [ "$L" = de ]; then echo "$1"; else echo "$2"; fi; }

if [ "$1" = "--remove" ]; then
    [ -f "$INIT" ] && sh "$INIT" stop
    rm -f "$INIT" /etc/rc?.d/[SK]??nasgui "$CONF"
    rm -rf "$DEST" "$DEST.old" "$DEST.new"
    m "Entfernt. Die smb.conf-Sicherungen bleiben unter /var/lib/nasgui." \
      "Removed. The smb.conf backups are kept in /var/lib/nasgui."
    exit 0
fi

[ "$SRC" = "$DEST" ] && { m "Bereits installiert. Nur --remove ist von hier aus moeglich." \
    "Already installed. Only --remove works from here."; exit 1; }

m "Pruefe Voraussetzungen ..." "Checking requirements ..."
for mod in http.server http.client shutil struct fcntl json hashlib hmac socketserver subprocess tempfile threading urllib.parse signal; do
    if ! python3 -c "import $mod" 2>/dev/null; then
        m "  FEHLT: Python-Modul $mod" "  MISSING: Python module $mod"; missing=1
    fi
done
if [ -n "$missing" ]; then
    m "Abbruch, es wurde nichts veraendert. Versuch:" "Aborted, nothing was changed. Try:"
    echo "  opkg update && opkg install samba smartmontools python3-netserver python3-json python3-fcntl"
    exit 1
fi
for c in testparm smbpasswd pdbedit smbcontrol smartctl hdparm; do
    command -v $c >/dev/null 2>&1 ||
        m "  Hinweis: $c fehlt, die zugehoerige Funktion geht nicht." "  Note: $c is missing, its function will not work."
done
[ -f /etc/samba/smb.conf ] || { m "Abbruch: /etc/samba/smb.conf nicht gefunden." "Aborted: /etc/samba/smb.conf not found."; exit 1; }

[ -f "$INIT" ] && sh "$INIT" stop
set -e
mkdir -p "$DEST/static"
cp "$SRC"/*.py "$SRC/nasgui.init" "$SRC/install.sh" "$DEST/"
cp "$SRC"/static/* "$DEST/static/"
cp "$SRC/nasgui.init" "$INIT"
chmod 755 "$INIT"
[ -f "$CONF" ] || python3 "$DEST/nasgui.py" --set-password --lang "$L"
for l in 2 3 4 5; do if [ -d /etc/rc$l.d ]; then ln -sf ../init.d/nasgui /etc/rc$l.d/S95nasgui; fi; done
for l in 0 6; do if [ -d /etc/rc$l.d ]; then ln -sf ../init.d/nasgui /etc/rc$l.d/K05nasgui; fi; done
sh "$INIT" start
m "Fertig: http://$(hostname):8080 oder http://<IP der Box>:8080" \
  "Done: http://$(hostname):8080 or http://<IP of the box>:8080"
