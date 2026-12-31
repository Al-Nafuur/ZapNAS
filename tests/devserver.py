"""Test environment: real interface, real testparm, stubs for every command that changes the system."""
import atexit, json, os, shutil, signal, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nasgui"))
SMB = """# Meine Konfiguration
[global]
    workgroup = WORKGROUP
    server string = mybox   ; bleibt
    include = {t}/extra.conf

# --- Platte ---
[Daten]
    path = {t}/media/DISK_1
    writeable = yes
    public = yes
    vfs objects = streams_xattr
    ; ein Kommentar

# gehoert zu Musik
[Musik]
    comment = Alles \\
      Laute
    path = {t}/media/DISK_1/Musik
    read only = yes
    valid users = anna, "bernd"
"""
STUBS = {
    "pdbedit": 'while read u; do echo "$u:1000:"; done < "$T/smbusers"',
    "smbpasswd": 'if [ "$1" = -x ]; then grep -vx "$2" "$T/smbusers" > "$T/u"; mv "$T/u" "$T/smbusers"; '
                 'else read a; read b; [ "$a" = "$b" ] || exit 1; echo "$a" > "$T/lastpw"; grep -qx "$3" "$T/smbusers" || echo "$3" >> "$T/smbusers"; fi',
    "useradd": 'echo "$4:x:1001:1001::/:/bin/false" >> "$T/passwd"',
    "smbcontrol": "exit 0",
    "init": 'echo "$1" > "$T/init-level"',
    "hdparm": '[ "$1" = -C ] && printf "\\n$2:\\n drive state is:  active/idle\\n"; echo "$*" >> "$T/hdparm.log"',
    "smartctl": 'cat "$T/smart.txt"',
}
SMART = """smartctl 7.1
=== START OF INFORMATION SECTION ===
Device Model:     Beispiel HDD 1TB
Rotation Rate:    5400 rpm
SMART overall-health self-assessment test result: PASSED
ID# ATTRIBUTE_NAME          FLAG     VALUE WORST THRESH TYPE      UPDATED  WHEN_FAILED RAW_VALUE
  5 Reallocated_Sector_Ct   0x0033   100   100   010    Pre-fail  Always       -       0
194 Temperature_Celsius     0x0022   064   050   000    Old_age   Always       -       36 (Min/Max 14/50)
197 Current_Pending_Sector  0x0032   100   100   000    Old_age   Always       -       8
"""


DAEMON = """#!/bin/sh
{trap}
while [ -e "$0" ]; do sleep 1; done
"""
INIT = """#!/bin/sh
stop() {{ kill $(cat {t}/{name}.pid); }}
# The daemon keeps stdout open, that must not block the interface
start() {{ {t}/bin/{name} & echo $! > {t}/{name}.pid; }}
case "$1" in
{cases}
esac
"""


def put_service(t, script, name, cases="start) start ;;\nstop) stop ;;\nrestart) stop; start ;;", trap=""):
    """A start script and a harmless process with the given name. It ends when the test folder is gone."""
    for path, text in (("bin/" + name, DAEMON.format(trap=trap)),
                       ("init.d/" + script, INIT.format(t=t, name=name, cases=cases))):
        with open(os.path.join(t, path), "w") as f:
            f.write(text)
        os.chmod(os.path.join(t, path), 0o755)


def setup(port=0):
    t = os.path.realpath(tempfile.mkdtemp(prefix="nasgui-"))
    atexit.register(shutil.rmtree, t, ignore_errors=True)  # also ends the processes of put_service
    for d in ("bin", "init.d", "media/DISK_1/Musik", "media/DISK_1/Fotos/2024", "backup"):
        os.makedirs(os.path.join(t, d))
    def put(name, text, mode=0o644):
        with open(os.path.join(t, name), "w") as f:
            f.write(text)
        os.chmod(os.path.join(t, name), mode)
    for name, body in STUBS.items():
        put("bin/" + name, "#!/bin/sh\nT='%s'\n%s\n" % (t, body), 0o755)
    put("smb.conf", SMB.format(t=t), 0o640)
    put("extra.conf", "[Extern]\n    path = %s/media/DISK_1/Fotos" % t)
    put("smbusers", "anna\nbernd\n")
    put("passwd", "root:x:0:0::/:/bin/sh\nanna:x:1000:1000::/:/bin/false\n")
    put("smart.txt", SMART)
    put_service(t, "samba.sh", "smbd")
    put("init.d/minidlna", "#!/bin/sh\necho kaputt\nexit 1\n")
    put("messages", "Dec 31 02:00:00 mybox user.info <b>Testeintrag</b>\n")
    put("nasgui.json", json.dumps({
        "listen": "127.0.0.1", "port": port, "smb_conf": t + "/smb.conf", "share_roots": [t + "/media"],
        "backup_dir": t + "/backup/x", "init_dir": t + "/init.d", "passwd_file": t + "/passwd", "app_dir": t + "/app", "update_state": t + "/update.json",
        "spindown_script": t + "/hddsleep.sh",
        "logs": {"System": [t + "/messages"]}}))
    shutil.copytree(os.path.join(ROOT, "nasgui"), t + "/app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(os.path.join(ROOT, "nasgui/nasgui.init"), t + "/init.d/nasgui")
    shutil.copy(os.path.join(ROOT, "contrib/hddsleep.sh"), t + "/hddsleep.sh")
    os.chmod(t + "/hddsleep.sh", 0o755)
    os.environ["PATH"] = t + "/bin:" + os.environ["PATH"]
    os.environ["NASGUI_CONFIG"] = t + "/nasgui.json"
    import nasgui
    nasgui.system_devices = lambda: set()
    nasgui.block_devices = lambda: [
        {"name": "sda", "usb": False, "model": "ATA Beispiel HDD", "size": 10 ** 12},
        {"name": "sdb", "usb": True, "model": "USB Stick", "size": 4 * 10 ** 9}]
    if port:  # only for viewing in a browser: values like on a real box
        nasgui.mounts = lambda: [
            dict(device=d, mount=m, fs=f, also=a, total=t * 1024, used=u * 1024, free=v * 1024) for d, m, f, a, t, u, v in (
                ("ubi0:rootfs", "/", "ubifs", [], 99888, 93780, 6108),
                ("/dev/sdb1", "/media/FLASHUSB", "ext4", ["/usr", "/var"], 3824884, 517000, 3110256),
                ("/dev/sda1", "/media/DISK_1", "ext4", [], 960386076, 329035428, 582512520))]
    put("oled0", "")  # a regular file instead of the device
    nasgui.display.DEVICES = [t + "/oled0"]
    nasgui.display.is_device = os.path.exists
    nasgui.load_config()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    atexit.register(lambda: [os.kill(p, signal.SIGTERM) for p in nasgui.spindown_pids()])
    nasgui.save_password("geheim-123")
    server = nasgui.Server(("127.0.0.1", port), nasgui.Handler)
    return t, nasgui, server


if __name__ == "__main__":
    import threading, time
    t, app, server = setup(8099)

    def finisher(version):  # the restart is only simulated: sessions gone, result saved
        def done():
            with open(t + "/update.json", "w") as f:
                json.dump({"version": version, "ok": True, "time": time.time()}, f)
            app.SESSIONS.clear()
            app.UPDATING.clear()
        threading.Timer(4, done).start()
    app.start_finisher = finisher
    app.start_panel()
    print("Test environment:", t, flush=True)
    server.serve_forever()
