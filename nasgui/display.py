"""Text on the front display of the box.

The display of the Vu+ Uno takes one line of text, but only if exactly 12
characters are written at once. The driver ignores anything else.
"""
import fcntl
import os
import re
import socket
import stat
import struct
import threading

from lang import tr

DEVICES = ["/dev/dbox/oled0", "/dev/oled0", "/dev/dbox/lcd0"]
ITEMS = ("ip", "free", "disk", "cpu", "ram")
DEFAULT = {"enabled": True, "items": ["ip", "free", "disk"], "seconds": 5}
WIDTH = 12
TEXT_IOCTL = 0x1015


def is_device(path):
    """Real devices only: a "printf > /dev/..." may have created a regular file there."""
    try:
        return stat.S_ISCHR(os.stat(path).st_mode)
    except OSError:
        return False


def find_device():
    return next((p for p in DEVICES if is_device(p)), None)


def pages(text):
    """Spread long texts over several screens, split IP addresses in the middle."""
    text = re.sub(r"[^ -~]", "?", text)
    if len(text) <= WIDTH:
        return [text]
    m = re.match(r"^(\d+\.\d+\.)(\d+\.\d+)$", text)
    if m:
        return ["IP " + m.group(1), "   " + m.group(2)]
    return [text[i:i + WIDTH] for i in range(0, len(text), WIDTH)]


def ip_address():
    # connect() on a UDP socket sends nothing but selects our own address
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("198.51.100.1", 9))
        return s.getsockname()[0]
    except OSError:
        return tr("Kein Netz")
    finally:
        s.close()


def short_size(n):
    units = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    while n >= 999.5 and i < 4:
        n /= 1000.0
        i += 1
    return ("%.1f %s" if n < 10 and i == 4 else "%.0f %s") % (n, units[i])


def ram_text(used, total):
    """"RAM:52/282MB"; if that gets too long, "M" is enough as the unit."""
    unit, size = ("GB", 1e9) if total >= 999.5e6 else ("MB", 1e6)
    text = "RAM:%.0f/%.0f%s" % (used / size, total / size, unit)
    return text if len(text) <= WIDTH else text[:-1]


def valid(settings):
    s = settings
    return (isinstance(s, dict) and type(s.get("enabled")) is bool
            and isinstance(s.get("items"), list) and len(set(map(str, s["items"]))) == len(s["items"])
            and all(i in ITEMS for i in s["items"]) and (s["items"] or not s["enabled"])
            and type(s.get("seconds")) is int and 2 <= s["seconds"] <= 60)


class Display(threading.Thread):
    """A thread of its own, so a hanging driver does not block the web interface."""

    def __init__(self, settings, sources):
        threading.Thread.__init__(self, daemon=True)
        self.settings = settings  # function returning the current settings
        self.sources = sources    # item -> function returning text or None
        self.wake = threading.Event()
        self.current, self.error = "", ""
        self.fd = None

    def open(self):
        """Like Enigma2: open, switch mode and keep it open. On close the driver
        drops the text and shows "VU+ Uno" again."""
        path = find_device()
        if not path:
            return False
        self.fd = os.open(path, os.O_RDWR)  # without O_CREAT
        try:
            fcntl.ioctl(self.fd, TEXT_IOCTL, struct.pack("i", 1))
        except OSError:
            pass  # Enigma2 ignores the result as well
        return True

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def write(self, text):
        try:
            if self.fd is None and not self.open():
                self.current, self.error = "", ""
                return
            os.write(self.fd, text[:WIDTH].ljust(WIDTH).encode("ascii"))
            self.current, self.error = text.strip(), ""
        except OSError as e:
            self.current, self.error = "", e.strerror or str(e)
            self.close()  # reopen for the next text

    def source(self, item):
        try:
            return self.sources[item]()
        except Exception as e:  # one failing item must not hold up the others
            print("Display, %s: %r" % (item, e), flush=True)
            return None

    def show(self, text, s):
        """False as soon as the settings have changed."""
        for page in pages(text):
            self.write(page)
            if self.wake.wait(s["seconds"]):
                return False
        return True

    def run(self):
        blank = False
        while True:
            self.wake.clear()
            s = self.settings()
            if not s["enabled"] or not find_device():
                if not blank:  # leave it blank and open, otherwise "VU+ Uno" shows up
                    self.write("")
                    blank = True
                self.wake.wait(60)
                continue
            blank, shown = False, False
            for item in s["items"]:
                text = self.source(item)
                if text:
                    shown = True
                    if not self.show(text, s):
                        break
            if not shown:
                self.show("ZapNAS", s)
