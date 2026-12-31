"""Update by upload: check the package, install it, roll back if it does not start.

A package is a JSON file holding the program files as text. That way no archive
format is needed, and file names can be checked strictly.
The checksum detects damaged files, it is not a signature.
"""
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import time

from lang import tr

FORMAT = "zapnas-update-1"
REQUIRED = {"nasgui.py", "smbconf.py", "updater.py", "display.py", "lang.py", "nasgui.init", "install.sh",
            "static/index.html", "static/app.js", "static/i18n.js", "static/style.css"}
NAME = re.compile(r"(static/)?[a-z][a-z0-9_]*\.(py|js|css|html|init|sh)")


class UpdateError(Exception):
    pass


def digest(version, files):
    h = hashlib.sha256(version.encode())
    for name in sorted(files):
        data = files[name].encode()
        h.update(("\0%s\0%d\0" % (name, len(data))).encode())
        h.update(data)
    return h.hexdigest()


def validate(package):
    if not isinstance(package, dict) or package.get("format") != FORMAT:
        raise UpdateError(tr("Das ist kein ZapNAS-Update."))
    version, files = package.get("version"), package.get("files")
    if not isinstance(version, str) or not re.fullmatch(r"\d{1,3}(\.\d{1,3}){1,2}", version):
        raise UpdateError(tr("Die Versionsnummer im Update fehlt oder ist ungültig."))
    if not isinstance(files, dict) or not all(isinstance(v, str) for v in files.values()):
        raise UpdateError(tr("Das Update enthält keine lesbaren Dateien."))
    bad = [n for n in files if not NAME.fullmatch(n)]
    if bad:
        raise UpdateError(tr("Unzulässiger Dateiname im Update: %s") % bad[0][:60])
    missing = REQUIRED - set(files)
    if missing:
        raise UpdateError(tr("Im Update fehlt: %s") % ", ".join(sorted(missing)))
    try:
        intact = digest(version, files) == package.get("sha256")
    except UnicodeError:
        intact = False
    if not intact:
        raise UpdateError(tr("Die Prüfsumme stimmt nicht. Die Datei ist beschädigt."))
    for name, text in files.items():
        if name.endswith(".py"):
            try:
                compile(text, name, "exec")
            except (SyntaxError, ValueError) as e:
                raise UpdateError(tr("%s läuft nicht mit dem Python dieser Box: %s") % (name, e))
    return version, files


def write_file(path, text, mode):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(path, mode)


def install(package, app_dir, init_file, run):
    """Checks the package and swaps the program folder. The old version is kept as .old."""
    version, files = validate(package)
    new, old = app_dir + ".new", app_dir + ".old"
    shutil.rmtree(new, ignore_errors=True)
    try:
        os.makedirs(os.path.join(new, "static"), 0o755)
        for name, text in files.items():
            write_file(os.path.join(new, name), text, 0o644)
        # Trial run of the new version with the real configuration, before switching over
        code, out = run([sys.executable or "python3", "-B", os.path.join(new, "nasgui.py"), "--check"])
        if code or out.strip() != version:
            raise UpdateError(tr("Der Probelauf der neuen Version ist gescheitert: ") + out.strip()[-200:])
        shutil.rmtree(old, ignore_errors=True)
        os.rename(app_dir, old)
        try:
            os.rename(new, app_dir)
            swap_init(app_dir, init_file)
        except OSError:
            restore(app_dir, init_file)
            raise
    finally:
        shutil.rmtree(new, ignore_errors=True)
    return version


def swap_init(app_dir, init_file):
    source = os.path.join(app_dir, "nasgui.init")
    if not os.path.isfile(source):
        return
    with open(source, encoding="utf-8", newline="") as f:
        text = f.read()
    write_file(init_file + ".nasgui-tmp", text, 0o755)
    os.replace(init_file + ".nasgui-tmp", init_file)


def restore(app_dir, init_file):
    old = app_dir + ".old"
    if os.path.isdir(old):
        shutil.rmtree(app_dir, ignore_errors=True)
        shutil.copytree(old, app_dir)
        swap_init(app_dir, init_file)


def read_pid(path):
    try:
        with open(path) as f:
            return int(f.read())
    except (OSError, ValueError):
        return 0


def answers(cfg, old_pid):
    """Is a new process running, and does it answer requests?"""
    pid = read_pid(cfg["pid_file"])
    if not pid or pid == old_pid or not os.path.exists("/proc/%d" % pid):
        return False
    host = "127.0.0.1" if cfg["listen"] in ("", "0.0.0.0") else cfg["listen"]
    try:
        c = http.client.HTTPConnection(host, int(cfg["port"]), timeout=5)
        c.request("GET", "/api/session")
        ok = c.getresponse().status == 200
        c.close()
        return ok
    except (OSError, http.client.HTTPException):
        return False


def finish(cfg, app_dir, init_file, version, old_pid, wait=60):
    """Runs as a separate process from the old version: restart, check and
    restore the old version if necessary."""
    def service(action):
        return subprocess.call(["/bin/sh", init_file, action], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def wait_up():
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if answers(cfg, old_pid):
                time.sleep(2)  # no crash right after the start
                if answers(cfg, old_pid):
                    return True
            time.sleep(1)
        return False

    time.sleep(1)  # let the response to the browser get out first
    # If the new version crashes on startup, the init script reports an error
    ok = service("restart") == 0 and wait_up()
    if not ok:
        service("stop")
        restore(app_dir, init_file)
        service("start")
    os.makedirs(os.path.dirname(cfg["update_state"]), exist_ok=True)
    write_file(cfg["update_state"], json.dumps(
        {"version": version, "ok": ok, "time": time.time()}), 0o600)
    return ok
