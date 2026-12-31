#!/usr/bin/env python3
"""ZapNAS: web interface for Enigma2-based set-top boxes turned into a NAS. Standard library only, Python 3.7 or later."""
import base64
import hashlib
import hmac
import json
import os
import re
import signal
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import display  # noqa: E402
import icons  # noqa: E402
import lang  # noqa: E402
import smbconf  # noqa: E402
import updater  # noqa: E402
from lang import tr  # noqa: E402

VERSION = "1.1.1"
RELEASE = "Buffered Broadcast"
CONFIG_FILE = os.environ.get("NASGUI_CONFIG", "/etc/nasgui.json")
DEFAULTS = {
    "listen": "0.0.0.0",
    "port": 8080,
    "password": "",
    "display": {},
    "language": "de",  # the installer asks; no entry means an older, German-only installation
    "smb_conf": "/etc/samba/smb.conf",
    "share_roots": ["/media"],
    "backup_dir": "/var/lib/nasgui/backups",
    "pid_file": "/run/nasgui.pid",
    "init_dir": "/etc/init.d",
    "app_dir": HERE,
    "update_state": "/var/lib/nasgui/update.json",
    "passwd_file": "/etc/passwd",
    "spindown_script": "/usr/local/bin/hddsleep.sh",
    "logs": {
        "System": ["/var/log/messages"],
        "Samba": ["/var/log/samba/log.smbd", "/var/log/log.smbd", "/var/log/samba/smbd.log"],
        "ZapNAS": ["/var/log/nasgui.log"],
    },
}
SERVICES = {
    "samba": ("Samba (Windows-Freigaben)", ["samba.sh", "samba", "smb"], ["smbd"]),
    "nfs": ("NFS", ["nfsserver", "nfs-server", "nfs"], ["nfsd", "rpc.mountd"]),
    "minidlna": ("MiniDLNA (Medienserver)", ["minidlna", "minidlna.sh"], ["minidlnad"]),
    "wsdd": ("WSDD (Windows-Netzwerkumgebung)", ["wsdd", "wsdd.sh"], ["wsdd"]),
    "avahi": ("Avahi (.local-Namen)", ["avahi-daemon"], ["avahi-daemon"]),
    "minisatip": ("minisatip (SAT>IP-Server)", ["minisatip"], ["minisatip"]),
}
WAIT = {"stop": 3, "term": 10, "start": 5, "settle": 1}  # seconds, see api_service_action
REAL_FS = ("ext2", "ext3", "ext4", "ubifs", "vfat", "exfat", "ntfs", "fuseblk", "xfs", "btrfs", "hfsplus")
ITERATIONS = 50000
SESSION_IDLE = 12 * 3600
NEVER = 999999999  # seconds; with 0 the script would spin the disk down all the time
MAX_BODY = 64 * 1024
MAX_UPDATE = 2 * 1024 * 1024
CFG = {}
SESSIONS = {}
FAILS = {}
LOCK = threading.RLock()
UPDATING = threading.Event()
PANEL = None


class ApiError(Exception):
    def __init__(self, message, status=400):
        Exception.__init__(self, message)
        self.status = status


# ---------------------------------------------------------------- Helpers

def load_config():
    CFG.clear()
    CFG.update(DEFAULTS)
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, encoding="utf-8") as f:
            CFG.update(json.load(f))
    lang.use(CFG["language"])


def write_atomic(path, text, mode=None):
    path = os.path.realpath(path)
    if mode is None:
        mode = os.stat(path).st_mode & 0o7777 if os.path.exists(path) else 0o644
    tmp = "%s.nasgui-tmp" % path
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "w", newline="", **smbconf.ENC) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except OSError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def save_password(password):
    if len(password) < 8:
        raise ApiError(tr("Das Passwort braucht mindestens 8 Zeichen."))
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    stored = "%d$%s$%s" % (ITERATIONS, salt.hex(), digest.hex())
    save_setting("password", stored)


def save_setting(key, value):
    data = {}
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
    data[key] = value
    write_atomic(CONFIG_FILE, json.dumps(data, indent=2) + "\n", 0o600)
    CFG[key] = value


def check_password(password):
    try:
        rounds, salt, digest = CFG["password"].split("$")
        test = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(test.hex(), digest)
    except ValueError:
        return False


def run(args, stdin=None, timeout=30):
    """Run a command without a shell. Output goes to a file instead of a pipe:
    init scripts leave daemons behind that would keep a pipe open."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as src:
        if stdin is not None:
            src.write(stdin.encode())
            src.seek(0)
        try:
            proc = subprocess.Popen(args, stdin=src, stdout=out, stderr=subprocess.STDOUT,
                                    start_new_session=True, cwd="/")
            code = proc.wait(timeout)
        except FileNotFoundError:
            return 127, tr("Programm nicht gefunden: %s") % args[0]
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            return 124, tr("Zeitüberschreitung bei %s") % args[0]
        out.seek(0)
        return code, out.read().decode("utf-8", "replace")


def read(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return default


def last_line(text):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    return lines[-1] if lines else tr("keine Ausgabe")


def text_field(data, key, limit=200):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > limit:
        raise ApiError(tr("Ungültiger Wert für %s.") % key)
    value = value.strip()
    if re.search(r"[\x00-\x1f\x7f\\]", value):
        raise ApiError(tr("Steuerzeichen und Backslashes sind nicht erlaubt."))
    return value


# ---------------------------------------------------------------- Status

def mounts():
    seen = {}
    for line in read("/proc/mounts").splitlines():
        dev, point, fs = line.split()[:3]
        if fs not in REAL_FS:
            continue
        point = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), point)
        if dev in seen:
            seen[dev]["also"].append(point)
            continue
        try:
            st = os.statvfs(point)
        except OSError:
            continue
        if not st.f_blocks:
            continue
        seen[dev] = {"device": dev, "mount": point, "fs": fs, "also": [],
                     "total": st.f_blocks * st.f_frsize,
                     "used": (st.f_blocks - st.f_bfree) * st.f_frsize,
                     "free": st.f_bavail * st.f_frsize}
    return list(seen.values())


def cpu_times():
    """Busy and total time of all cores since boot. Waiting for the disk counts as idle."""
    v = [int(x) for x in read("/proc/stat").split("\n", 1)[0].split()[1:9]]
    total = sum(v)
    return {"busy": total - v[3] - v[4], "total": total}


def memory():
    mem = {}
    for line in read("/proc/meminfo").splitlines():
        key, value = line.split(":", 1)
        mem[key] = int(value.split()[0]) * 1024
    free = mem.get("MemAvailable")
    if free is None:  # kernels before 3.14
        free = mem["MemFree"] + mem.get("Buffers", 0) + mem.get("Cached", 0)
    return mem["MemTotal"] - free, mem["MemTotal"]


def api_status(_):
    mem_used, mem_total = memory()
    net = []
    for name in sorted(os.listdir("/sys/class/net")):
        base = "/sys/class/net/%s/" % name
        if name == "lo" or read(base + "operstate") == "down":
            continue
        net.append({"name": name, "speed": read(base + "speed"),
                    "rx": int(read(base + "statistics/rx_bytes", "0")),
                    "tx": int(read(base + "statistics/tx_bytes", "0"))})
    return {"host": os.uname().nodename, "kernel": os.uname().release, "version": VERSION, "release": RELEASE,
            "uptime": float(read("/proc/uptime", "0").split()[0]), "time": time.time(),
            "cpu": cpu_times(), "cpus": os.cpu_count() or 1,
            "mem_total": mem_total, "mem_used": mem_used,
            "net": net, "mounts": mounts()}


# ---------------------------------------------------------------- Disks

def block_devices():
    result = []
    for name in sorted(os.listdir("/sys/block")):
        if not re.match(r"^sd[a-z]+$", name):
            continue
        base = "/sys/block/%s" % name
        result.append({"name": name, "usb": "/usb" in os.path.realpath(base),
                       "model": (read(base + "/device/vendor") + " " + read(base + "/device/model")).strip(),
                       "size": int(read(base + "/size", "0")) * 512})
    return result


def find_disk(name):
    for dev in block_devices():
        if dev["name"] == name:
            return dev
    raise ApiError(tr("Unbekannte Platte."), 404)


def disk_state(disk):
    if disk["usb"]:
        return "unknown"
    _, out = run(["hdparm", "-C", "/dev/" + disk["name"]], timeout=10)
    m = re.search(r"drive state is:\s+(\S+)", out)
    if not m or m.group(1) == "unknown":
        return "unknown"
    return "standby" if m.group(1) in ("standby", "sleeping") else "active"


def api_disks(_):
    disks = block_devices()
    for d in disks:
        d["state"] = disk_state(d)
    spin = read_spindown()
    for d in disks:
        d["spindown"] = None
        if spin and spin["disk"] == d["name"]:
            d["spindown"] = {"minutes": 0 if spin["seconds"] >= NEVER else spin["seconds"] / 60,
                             "running": bool(spindown_pids())}
    return {"disks": disks}


def read_spindown():
    """Read DISK and TIMEOUT from the existing spindown script."""
    try:
        with open(CFG["spindown_script"], newline="", **smbconf.ENC) as f:
            text = f.read()
    except OSError:
        return None
    disk = re.search(r"^DISK=[\"']?(\w+)", text, re.M)
    timeout = re.search(r"^TIMEOUT=(\d+)[^\r\n]*", text, re.M)
    if not disk or not timeout:
        return None
    return {"disk": disk.group(1), "seconds": int(timeout.group(1)), "text": text, "span": timeout.span()}


def spindown_pids():
    return [int(pid) for pid in os.listdir("/proc") if pid.isdigit()
            and CFG["spindown_script"] in read("/proc/%s/cmdline" % pid).split("\0")[:3]]


def restart_spindown():
    old = spindown_pids()
    for pid in old:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    # Wait a moment: if init respawns the script itself, do not start a second instance
    time.sleep(1.5)
    if not set(spindown_pids()) - set(old):
        subprocess.Popen(["/bin/sh", CFG["spindown_script"]], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, cwd="/")


def api_spindown(data):
    minutes = data.get("minutes")
    if type(minutes) is not int or not (minutes == 0 or 5 <= minutes <= 720):
        raise ApiError(tr("Bitte 5 bis 720 Minuten oder „nie“ wählen."))
    with LOCK:
        spin = read_spindown()
        if not spin or spin["disk"] != data.get("dev"):
            raise ApiError(tr("Für diese Platte gibt es kein Spindown-Skript."), 404)
        start, end = spin["span"]
        line = ("TIMEOUT=%d   # " + tr("Sekunden bis Spindown (%s)")) % (
            minutes * 60 or NEVER, tr("%d Minuten") % minutes if minutes else tr("nie"))
        os.makedirs(CFG["backup_dir"], mode=0o700, exist_ok=True)
        name = "%s.%s" % (os.path.basename(CFG["spindown_script"]), time.strftime("%Y%m%d-%H%M%S"))
        write_atomic(os.path.join(CFG["backup_dir"], name), spin["text"], 0o600)
        # Replaces the file instead of overwriting it: the running shell still reads the old one
        write_atomic(CFG["spindown_script"], spin["text"][:start] + line + spin["text"][end:])
        prune_backups()
        restart_spindown()
    if not minutes:
        return {"message": tr("Die Platte schläft nicht mehr automatisch ein.")}
    return {"message": tr("Die Platte schläft jetzt nach %d Minuten ohne Zugriff ein.") % minutes}


def parse_smart(out):
    result = {"health": "", "info": [], "attributes": []}
    m = re.search(r"(?:self-assessment test result|SMART Health Status):\s*(.+)", out)
    if m:
        result["health"] = m.group(1).strip()
    for key in ("Device Model", "Model Number", "Serial Number", "Firmware Version", "Rotation Rate"):
        m = re.search(r"^%s:\s*(.+)$" % key, out, re.M)
        if m:
            result["info"].append([key, m.group(1).strip()])
    for line in out.splitlines():
        m = re.match(r"^\s*(\d+)\s+(\S+)\s+0x\w+\s+(\d+)\s+(\d+)\s+(\S+)\s+\S+\s+\S+\s+(\S+)\s+(.+)$", line)
        if m:
            result["attributes"].append({
                "id": int(m.group(1)), "name": m.group(2), "value": m.group(3), "worst": m.group(4),
                "threshold": m.group(5), "failed": m.group(6) != "-", "raw": m.group(7).strip()})
    return result


def api_smart(query):
    disk = find_disk(query.get("dev", ""))
    args = ["smartctl", "-n", "standby", "-i", "-H", "-A"]
    if disk["usb"]:
        args += ["-d", "sat"]
    code, out = run(args + ["/dev/" + disk["name"]], timeout=30)
    if code == 127:
        raise ApiError(out, 500)
    if re.search(r"Device is in (STANDBY|SLEEP)", out):
        return {"standby": True}
    result = parse_smart(out)
    if not result["health"] and not result["attributes"]:
        raise ApiError(tr("Keine SMART-Daten: ") + last_line(out), 502)
    return result


def api_disk_standby(data):
    disk = find_disk(data.get("dev", ""))
    if disk["usb"]:
        raise ApiError(tr("USB-Sticks lassen sich nicht in den Standby schicken."))
    run(["sync"])
    code, out = run(["hdparm", "-y", "/dev/" + disk["name"]])
    if code:
        raise ApiError("hdparm: " + last_line(out), 500)
    return {"message": tr("%s ist im Standby.") % disk["name"]}


# ---------------------------------------------------------------- Shares

def check_share_path(path, create=False):
    if not path.startswith("/") or "%" in path:
        raise ApiError(tr("Bitte einen vollständigen Pfad ohne Prozentzeichen angeben."))
    real = os.path.realpath(path)
    roots = [os.path.realpath(r) for r in CFG["share_roots"]]
    if not any(real.startswith(r + "/") for r in roots):
        raise ApiError(tr("Der Ordner muss unterhalb von %s liegen.") % ", ".join(roots))
    probe = real
    while not os.path.exists(probe):
        probe = os.path.dirname(probe)
    if probe in roots:
        raise ApiError(tr("Unter %s ist an dieser Stelle kein Laufwerk eingehängt.") % probe)
    if os.stat(probe).st_dev in system_devices():
        raise ApiError(tr("Dieses Laufwerk enthält das System (/usr oder /var) und wird nicht freigegeben."))
    if not os.path.isdir(real):
        if os.path.exists(real) or not create:
            raise ApiError(tr("Den Ordner %s gibt es nicht.") % real)
        os.makedirs(real, 0o775)
    return real


def system_devices():
    return {os.stat(p).st_dev for p in ("/", "/usr", "/var")}


def commit(conf, verify=None):
    """Back up, write, check with testparm, roll back on error."""
    changed = conf.changed()
    if not changed:
        return tr("Keine Änderung.")
    os.makedirs(CFG["backup_dir"], mode=0o700, exist_ok=True)
    stamp = "%s-%03d" % (time.strftime("%Y%m%d-%H%M%S"), int(time.time() * 1000) % 1000)
    for f in changed:
        name = "%s.%s" % (os.path.basename(f.path), stamp)
        write_atomic(os.path.join(CFG["backup_dir"], name), f.original, 0o600)
    try:
        for f in changed:
            write_atomic(f.path, f.text())
        code, out = run(["testparm", "-s", CFG["smb_conf"]])
        if code:
            raise ApiError(tr("testparm lehnt die Änderung ab, alter Stand ist wiederhergestellt: ") + last_line(out))
        if verify and "[%s]" % verify.lower() not in out.lower():
            raise ApiError(tr("Samba erkennt die Freigabe nicht, alter Stand ist wiederhergestellt."))
    except (ApiError, OSError):
        for f in changed:
            write_atomic(f.path, f.original)
        raise
    prune_backups()
    code, out = run(["smbcontrol", "smbd", "reload-config"])
    if code:
        return tr("Gespeichert. Samba hat nicht sofort neu geladen, bitte den Dienst neu starten.")
    return tr("Gespeichert und von Samba übernommen.")


def prune_backups(keep=30):
    files = [os.path.join(CFG["backup_dir"], n) for n in os.listdir(CFG["backup_dir"])]
    for old in sorted(files, key=os.path.getmtime)[:-keep]:
        os.unlink(old)


def api_shares(_):
    conf = smbconf.SmbConf(CFG["smb_conf"])
    return {"shares": conf.shares(), "skipped": conf.skipped,
            "guest_mapping": conf.global_value("map to guest", "Never")}


def api_share_save(data):
    name = text_field(data, "name", 60)
    if name.lower() in smbconf.SPECIAL:
        raise ApiError(tr("Dieser Name ist für Samba reserviert."))
    if data.get("new") and not re.match(r"^\w[\w .\-]*$", name):
        raise ApiError(tr("Der Name darf nur Buchstaben, Ziffern, Leerzeichen, Punkt, Binde- und Unterstrich enthalten."))
    users = data.get("valid_users", [])
    if not isinstance(users, list) or not all(
            isinstance(u, str) and re.match(r"^[@+&]{0,2}[\w.\-]+\$?$", u) for u in users):
        raise ApiError(tr("Ungültiger Benutzername in der Liste."))
    force = text_field(data, "force_user", 32)
    if force and force not in unix_users():
        raise ApiError(tr("Den Systembenutzer %s gibt es nicht.") % force)
    with LOCK:
        conf = smbconf.SmbConf(CFG["smb_conf"])
        found = conf.locate(name)
        if data.get("new"):
            if found:
                raise ApiError(tr("Eine Freigabe mit diesem Namen gibt es schon."), 409)
        elif not found:
            raise ApiError(tr("Diese Freigabe gibt es nicht mehr."), 404)
        elif len(found) > 1:
            raise ApiError(tr("Die Freigabe ist mehrfach definiert. Bitte von Hand bereinigen."), 409)
        old = next((s for s in conf.shares() if s["name"].lower() == name.lower()), smbconf.DEFAULTS)
        path = text_field(data, "path", 500)
        if path != old["path"]:
            path = check_share_path(path, bool(data.get("create")))
        new = {"path": path, "comment": text_field(data, "comment"), "force_user": force,
               "valid_users": users}
        for key in smbconf.BOOLS:
            new[key] = bool(data.get(key))
        # Only write what really changes
        fields = {}
        for key, value in new.items():
            if not data.get("new") and value == old[key]:
                continue
            if key in smbconf.BOOLS:
                fields[key] = "yes" if value else "no"
            elif key == "valid_users":
                fields[key] = ", ".join(value) or None
            else:
                fields[key] = value or None
        if data.get("new"):
            conf.main.add_section(name)
            target = conf.main
        else:
            target = found[0]
        target.set_fields(name, fields)
        return {"message": commit(conf, verify=name if name.isascii() else None)}


def api_share_delete(data):
    name = text_field(data, "name", 200)
    if name.lower() in smbconf.SPECIAL:
        raise ApiError(tr("Dieser Abschnitt wird nicht gelöscht."))
    with LOCK:
        conf = smbconf.SmbConf(CFG["smb_conf"])
        found = conf.locate(name)
        if len(found) != 1:
            raise ApiError(tr("Freigabe nicht gefunden oder mehrfach definiert."), 404)
        found[0].delete_section(name)
        return {"message": commit(conf) + tr(" Die Dateien bleiben erhalten.")}


def api_browse(query):
    roots = [os.path.realpath(r) for r in CFG["share_roots"]]
    path = os.path.realpath(query.get("path") or roots[0])
    if not any(path == r or path.startswith(r + "/") for r in roots):
        path = roots[0]
    system, dirs = system_devices(), []
    try:
        names = sorted(os.listdir(path), key=str.lower)
    except OSError as e:
        raise ApiError(tr("Ordner nicht lesbar: %s") % e.strerror)
    for name in names:
        full = os.path.join(path, name)
        try:
            name.encode("utf-8")
            if name.startswith(".") or os.path.islink(full) or not os.path.isdir(full):
                continue
            if path in roots and os.stat(full).st_dev in system:
                continue
        except (OSError, UnicodeError):
            continue
        dirs.append(name)
    return {"path": path, "parent": None if path in roots else os.path.dirname(path),
            "dirs": dirs, "selectable": path not in roots}


# ---------------------------------------------------------------- Users

def unix_users():
    return [l.split(":")[0] for l in read(CFG["passwd_file"]).splitlines() if ":" in l]


def samba_users():
    code, out = run(["pdbedit", "-L"])
    if code:
        raise ApiError(tr("Samba-Benutzer nicht lesbar: ") + last_line(out), 500)
    users = []
    for line in out.splitlines():
        m = re.match(r"^([\w.\-]+\$?):(\d+):", line)
        if m:
            users.append(m.group(1))
    return sorted(users)


def api_users(_):
    return {"users": samba_users(), "unix": unix_users()}


def api_user_save(data):
    name = data.get("name", "")
    password = data.get("password", "")
    if not isinstance(name, str) or not re.match(r"^[a-z_][a-z0-9_\-]{0,30}$", name):
        raise ApiError(tr("Benutzername: Kleinbuchstaben, Ziffern, Binde- und Unterstrich, höchstens 31 Zeichen."))
    if not isinstance(password, str) or not 4 <= len(password) <= 120 or re.search(r"[\r\n\x00]", password):
        raise ApiError(tr("Das Passwort braucht 4 bis 120 Zeichen."))
    with LOCK:
        exists = name in samba_users()
        if data.get("new") and exists:
            raise ApiError(tr("Diesen Samba-Benutzer gibt es schon."), 409)
        if not data.get("new") and not exists:
            raise ApiError(tr("Diesen Samba-Benutzer gibt es nicht."), 404)
        if name not in unix_users():
            # Account for file access only: no shell, no home, no login
            code, out = run(["useradd", "-M", "-s", "/bin/false", name])
            if code == 127:
                code, out = run(["adduser", "-D", "-H", "-s", "/bin/false", name])
            if code:
                raise ApiError(tr("Systembenutzer nicht angelegt: ") + last_line(out), 500)
        code, out = run(["smbpasswd", "-s", "-a", name], stdin="%s\n%s\n" % (password, password))
        if code:
            raise ApiError("smbpasswd: " + last_line(out), 500)
    return {"message": tr("Benutzer %s ist gespeichert.") % name}


def api_user_delete(data):
    name = data.get("name", "")
    with LOCK:
        if name not in samba_users():
            raise ApiError(tr("Diesen Samba-Benutzer gibt es nicht."), 404)
        code, out = run(["smbpasswd", "-x", name])
        if code:
            raise ApiError("smbpasswd: " + last_line(out), 500)
    return {"message": tr("Samba-Zugang von %s ist entfernt.") % name}


# ---------------------------------------------------------------- Services, logs, system

def running_names():
    names = set()
    for pid in os.listdir("/proc"):
        if pid.isdigit():
            names.add(read("/proc/%s/comm" % pid))
    return names


def init_script(key):
    for name in SERVICES[key][1]:
        path = os.path.join(CFG["init_dir"], name)
        if os.path.isfile(path):
            return path
    return None


def api_services(_):
    active = running_names()
    return {"services": [{"id": k, "label": tr(v[0]), "running": any(n in active for n in v[2])}
                         for k, v in SERVICES.items() if init_script(k)]}


def service_pids(key):
    """Running processes of a service, without those that have ended but were not collected yet."""
    found = set()
    for pid in os.listdir("/proc"):
        if pid.isdigit() and read("/proc/%s/comm" % pid) in SERVICES[key][2]:
            state = read("/proc/%s/stat" % pid).rpartition(")")[2].split()
            if state and state[0] != "Z":
                found.add(int(pid))
    return found


def wait_for(check, seconds):
    end = time.monotonic() + seconds
    while not check():
        if time.monotonic() > end:
            return False
        time.sleep(0.1)
    return True


def still_running(key):
    time.sleep(WAIT["settle"])  # some daemons only give up after their start script has finished
    return bool(service_pids(key))


# Do not trust the exit code of the start scripts. The one of MiniDLNA on OpenPLi 8.3 knows no
# "restart", reports success all the same, and its "stop" does not find the process.
def end_processes(key, old):
    def gone():
        return not old & service_pids(key)
    if wait_for(gone, WAIT["stop"]):
        return
    for pid in old & service_pids(key):
        if read("/proc/%d/cmdline" % pid):  # empty for the kernel threads of NFS
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
    if not wait_for(gone, WAIT["term"]):
        raise ApiError(tr("%s lässt sich nicht beenden.") % tr(SERVICES[key][0]), 500)


def start_service(key):
    code, out = run(["/bin/sh", init_script(key), "start"], timeout=60)
    if code:
        raise ApiError("%s: %s" % (tr(SERVICES[key][0]), last_line(out)), 500)
    if not wait_for(lambda: service_pids(key), WAIT["start"]) or not still_running(key):
        raise ApiError(tr("%s läuft nach dem Start nicht. Vielleicht steht der Grund in den Protokollen.")
                       % tr(SERVICES[key][0]), 500)


def api_service_action(data):
    key, action = data.get("id"), data.get("action")
    if key not in SERVICES or action not in ("start", "stop", "restart") or not init_script(key):
        raise ApiError(tr("Unbekannter Dienst oder unbekannte Aktion."))
    with LOCK:
        if action == "start":
            start_service(key)
        else:
            old = service_pids(key)
            code, out = run(["/bin/sh", init_script(key), action], timeout=60)
            end_processes(key, old)
            if action == "stop":
                if code and not old:
                    raise ApiError("%s: %s" % (tr(SERVICES[key][0]), last_line(out)), 500)
            elif not wait_for(lambda: service_pids(key), WAIT["settle"]) or not still_running(key):
                start_service(key)
    done = {"start": tr("gestartet"), "stop": tr("gestoppt"), "restart": tr("neu gestartet")}[action]
    return {"message": tr("%s wurde %s.") % (tr(SERVICES[key][0]), done)}


def api_logs(query):
    names = [n for n, paths in CFG["logs"].items() if any(os.path.isfile(p) for p in paths)]
    names.append("Kernel")
    name = query.get("name") or names[0]
    if name not in names:
        raise ApiError(tr("Unbekanntes Protokoll."), 404)
    if name == "Kernel":
        _, text = run(["dmesg"])
    else:
        path = next(p for p in CFG["logs"][name] if os.path.isfile(p))
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 64 * 1024))
            text = f.read().decode("utf-8", "replace")
    return {"names": names, "name": name, "text": "\n".join(text.splitlines()[-300:])}


def api_power(data):
    level = {"reboot": "6", "poweroff": "0"}.get(data.get("action"))
    if not level:
        raise ApiError(tr("Unbekannte Aktion."))
    run(["sync"])
    threading.Timer(1.0, run, [["init", level]]).start()
    return {"message": tr("Die Box startet neu.") if level == "6" else tr("Die Box fährt herunter.")}


def display_settings():
    s = dict(display.DEFAULT, **CFG["display"])
    return s if display.valid(s) else dict(display.DEFAULT)


def display_free():
    """Free space on the largest drive."""
    found = mounts()
    return tr("Frei: ") + display.short_size(max(found, key=lambda m: m["total"])["free"]) if found else None


def display_disk():
    disk = next((d for d in block_devices() if not d["usb"]), None)
    return {"active": tr("HDD aktiv"), "standby": "HDD Standby"}.get(disk_state(disk)) if disk else None


def display_cpu(last={}):
    """Load since the previous call; the first time, over half a second."""
    if not last:
        last.update(cpu_times())
        time.sleep(0.5)
    now = cpu_times()
    total, busy = now["total"] - last["total"], now["busy"] - last["busy"]
    last.update(now)
    return "CPU: %d%%" % min(100, max(0, round(100.0 * busy / total))) if total > 0 else None


def api_display(_):
    return {"device": display.find_device(), "settings": display_settings(),
            "current": PANEL.current if PANEL else "", "error": PANEL.error if PANEL else ""}


def api_display_save(data):
    s = {k: data.get(k) for k in display.DEFAULT}
    if not display.valid(s):
        raise ApiError(tr("Bitte mindestens eine Angabe und gültige Werte wählen."))
    with LOCK:
        save_setting("display", s)
    if PANEL:
        PANEL.wake.set()
    return {"message": tr("Die Display-Anzeige ist gespeichert.") if s["enabled"] else tr("Das Display bleibt jetzt leer.")}


def start_panel():
    global PANEL
    PANEL = display.Display(display_settings, {
        "ip": display.ip_address, "free": display_free, "disk": display_disk,
        "cpu": display_cpu, "ram": lambda: display.ram_text(*memory())})
    PANEL.start()


def api_update_info(_):
    try:
        last = json.loads(read(CFG["update_state"]) or "null")
    except ValueError:
        last = None
    return {"version": VERSION, "last": last}


def start_finisher(version):
    """The restart runs outside this process, using the code of the old version."""
    script = os.path.join(CFG["app_dir"] + ".old", "nasgui.py")
    subprocess.Popen([sys.executable or "python3", "-B", script, "--finish-update", version, str(os.getpid())],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, cwd="/")


def api_update(data):
    init_file = os.path.join(CFG["init_dir"], "nasgui")
    with LOCK:
        if UPDATING.is_set():
            raise ApiError(tr("Es läuft schon ein Update."), 409)
        try:
            version = updater.install(data, CFG["app_dir"], init_file, run)
        except updater.UpdateError as e:
            raise ApiError(str(e))
        except OSError as e:
            raise ApiError(tr("Update nicht eingespielt: %s") % e, 500)
        UPDATING.set()
        start_finisher(version)
    print(tr("Update auf %s eingespielt, Neustart folgt") % version, flush=True)
    return {"message": tr("Version %s ist eingespielt, die Oberfläche startet neu.") % version, "version": version}


def api_language(data):
    code = data.get("language")
    if code not in lang.LANGUAGES:
        raise ApiError(tr("Unbekannte Sprache."))
    with LOCK:
        save_setting("language", code)
        lang.use(code)
    if PANEL:
        PANEL.wake.set()
    return {"message": tr("Die Sprache ist jetzt Deutsch.")}


def api_password(data):
    if not check_password(str(data.get("old", ""))):
        raise ApiError(tr("Das bisherige Passwort stimmt nicht."), 403)
    with LOCK:
        save_password(str(data.get("new", "")))
        SESSIONS.clear()
    return {"message": tr("Passwort geändert. Bitte neu anmelden.")}


GET = {"/api/status": api_status, "/api/disks": api_disks, "/api/smart": api_smart,
       "/api/shares": api_shares, "/api/browse": api_browse, "/api/users": api_users,
       "/api/services": api_services, "/api/logs": api_logs,
       "/api/update": api_update_info, "/api/display": api_display}
POST = {"/api/disks/standby": api_disk_standby, "/api/disks/spindown": api_spindown,
        "/api/shares/save": api_share_save,
        "/api/shares/delete": api_share_delete, "/api/users/save": api_user_save,
        "/api/users/delete": api_user_delete, "/api/services": api_service_action,
        "/api/power": api_power, "/api/password": api_password,
        "/api/update": api_update, "/api/display": api_display_save, "/api/language": api_language}
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/i18n.js": ("i18n.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
# For the home screen of phones. "browser": without HTTPS a web app window brings nothing here.
MANIFEST = {"name": "ZapNAS", "short_name": "ZapNAS", "start_url": "/", "display": "browser",
            "background_color": "#14161a", "theme_color": "#14161a",
            "icons": [{"src": "/icon-%d.png" % n, "sizes": "%dx%d" % (n, n), "type": "image/png",
                       "purpose": purpose} for n in (192, 512) for purpose in ("any", "maskable")]}
IMAGES = {"/icon-%d.png" % n: base64.b64decode(data) for n, data in icons.PNG.items()}


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "nasgui"
    sys_version = ""
    timeout = 20

    def log_message(self, fmt, *args):
        if self.command != "GET":
            print("%s %s %s" % (time.strftime("%F %T"), self.client_address[0], fmt % args), flush=True)

    def reply(self, status, body, ctype="application/json", cookie=None):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype + ("" if ctype.startswith("image/") else "; charset=utf-8"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store" if ctype == "application/json" else "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'")
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def token(self):
        m = re.search(r"(?:^|;\s*)nasgui=([0-9a-f]{64})(?:;|$)", self.headers.get("Cookie", ""))
        return m.group(1) if m else ""

    def authed(self):
        token, now = self.token(), time.monotonic()
        with LOCK:
            seen = SESSIONS.get(token)
            if seen is None or now - seen > SESSION_IDLE:
                SESSIONS.pop(token, None)
                return False
            SESSIONS[token] = now
        return True

    def login(self, data):
        ip, now = self.client_address[0], time.monotonic()
        with LOCK:
            count, since = FAILS.get(ip, (0, now))
            if now - since > 60:
                count = 0
            if count >= 5:
                raise ApiError(tr("Zu viele Fehlversuche. Bitte eine Minute warten."), 429)
            FAILS[ip] = (count + 1, now)
        if not check_password(str(data.get("password", ""))):
            raise ApiError(tr("Das Passwort stimmt nicht."), 401)
        token = os.urandom(32).hex()
        with LOCK:
            FAILS.pop(ip, None)
            for old in [t for t, seen in SESSIONS.items() if now - seen > SESSION_IDLE]:
                del SESSIONS[old]
            SESSIONS[token] = now
        self.reply(200, {"message": tr("Angemeldet.")},
                   cookie="nasgui=%s; Path=/; HttpOnly; SameSite=Strict" % token)

    def guarded(self, func):
        try:
            func()
        except ApiError as e:
            self.reply(e.status, {"error": str(e)})
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:  # keep the service running and make the error visible
            print(tr("Fehler bei %s: %r") % (self.path, e), flush=True)
            self.reply(500, {"error": tr("Interner Fehler: %s") % e})

    def do_GET(self):
        self.guarded(self.handle_get)

    def do_POST(self):
        self.guarded(self.handle_post)

    def handle_get(self):
        url = urlsplit(self.path)
        if url.path in STATIC:
            name, ctype = STATIC[url.path]
            with open(os.path.join(HERE, "static", name), "rb") as f:
                return self.reply(200, f.read(), ctype)
        if url.path in IMAGES:
            return self.reply(200, IMAGES[url.path], "image/png")
        if url.path == "/manifest.webmanifest":
            return self.reply(200, MANIFEST, "application/manifest+json")
        if url.path == "/api/session":
            return self.reply(200, {"authed": self.authed(), "language": lang.current})
        if url.path not in GET:
            raise ApiError(tr("Nicht gefunden."), 404)
        if not self.authed():
            raise ApiError(tr("Bitte anmelden."), 401)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.reply(200, GET[url.path](query))

    def handle_post(self):
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        # Accept large requests only for updates and only after login
        update = urlsplit(self.path).path == "/api/update" and self.authed()
        if not 0 <= length <= (MAX_UPDATE if update else MAX_BODY):
            self.close_connection = True
            raise ApiError(tr("Anfrage zu groß oder ohne Länge."), 413)
        body = self.rfile.read(length)
        # Custom header: other websites cannot send it along (CSRF)
        if self.headers.get("X-Nasgui") != "1":
            raise ApiError(tr("Anfrage abgelehnt."), 403)
        try:
            data = json.loads(body.decode("utf-8") or "{}")
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise ApiError(tr("Ungültige Anfrage."))
        path = urlsplit(self.path).path
        if path == "/api/login":
            return self.login(data)
        if not self.authed():
            raise ApiError(tr("Bitte anmelden."), 401)
        if path == "/api/logout":
            with LOCK:
                SESSIONS.pop(self.token(), None)
            return self.reply(200, {"message": tr("Abgemeldet.")}, cookie="nasgui=; Path=/; Max-Age=0")
        if path not in POST:
            raise ApiError(tr("Nicht gefunden."), 404)
        self.reply(200, POST[path](data))


class Server(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            HTTPServer.handle_error(self, request, client_address)

    def server_bind(self):  # without reverse DNS, which can hang during boot
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def daemonize():
    if os.fork():
        os._exit(0)
    os.setsid()
    if os.fork():
        os._exit(0)
    os.chdir("/")
    log = os.open("/var/log/nasgui.log", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.dup2(log, 1)
    os.dup2(log, 2)


def ask_password():
    def prompt(text):
        sys.stdout.write(text)
        sys.stdout.flush()
        line = sys.stdin.readline().rstrip("\n")
        print()
        return line
    tty = sys.stdin.isatty()
    if tty:
        os.system("stty -echo")
    try:
        first = prompt(tr("Neues Passwort für die Web-GUI (mind. 8 Zeichen): "))
        if tty and first != prompt(tr("Noch einmal: ")):
            sys.exit(tr("Die Passwörter stimmen nicht überein."))
    finally:
        if tty:
            os.system("stty echo")
    try:
        save_password(first)
    except ApiError as e:
        sys.exit(str(e))
    print(tr("Passwort gespeichert."))


def main():
    load_config()
    if "--set-password" in sys.argv:
        if "--lang" in sys.argv:
            lang.use(sys.argv[sys.argv.index("--lang") + 1])
        ask_password()
        return save_setting("language", lang.current)
    if "--check" in sys.argv:  # trial run before an update
        return print(VERSION)
    if "--finish-update" in sys.argv:
        version, pid = sys.argv[sys.argv.index("--finish-update") + 1:][:2]
        # this script is located in <app_dir>.old
        app_dir = HERE[:-4] if HERE.endswith(".old") else HERE
        updater.finish(CFG, app_dir, os.path.join(CFG["init_dir"], "nasgui"), version, int(pid))
        return None
    if not CFG["password"]:
        sys.exit(tr("Noch kein Passwort gesetzt. Bitte zuerst: nasgui.py --set-password"))
    server = Server((CFG["listen"], int(CFG["port"])), Handler)
    if "--daemon" in sys.argv:
        daemonize()
        with open(CFG["pid_file"], "w") as f:
            f.write("%d\n" % os.getpid())
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))
    start_panel()  # only after the fork, threads do not survive it
    print(tr("%s %s auf Port %s") % ("ZapNAS", VERSION, CFG["port"]), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
