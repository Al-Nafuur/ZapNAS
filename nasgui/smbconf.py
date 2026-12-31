"""Line-preserving editor for smb.conf (including "include" files).

Only the parameters managed by the web interface are touched. Comments,
order and all other parameters stay as they are.
"""
import os
import re

ENC = dict(encoding="utf-8", errors="surrogateescape")
SPECIAL = ("global", "homes", "printers", "print$")

# parameter name (lower case, no spaces) -> (field, inverted)
ALIASES = {
    "path": ("path", False), "directory": ("path", False),
    "comment": ("comment", False),
    "readonly": ("read_only", False),
    "writeable": ("read_only", True), "writable": ("read_only", True),
    "writeok": ("read_only", True),
    "guestok": ("guest_ok", False), "public": ("guest_ok", False),
    "browseable": ("browseable", False), "browsable": ("browseable", False),
    "validusers": ("valid_users", False),
    "forceuser": ("force_user", False),
}
WRITE_AS = {
    "path": "path", "comment": "comment", "read_only": "read only",
    "guest_ok": "guest ok", "browseable": "browseable",
    "valid_users": "valid users", "force_user": "force user",
}
BOOLS = ("read_only", "guest_ok", "browseable")
DEFAULTS = {"path": "", "comment": "", "read_only": True, "guest_ok": False,
            "browseable": True, "valid_users": [], "force_user": ""}


class ConfError(Exception):
    pass


def norm(key):
    return re.sub(r"\s+", "", key).lower()


def to_bool(value):
    return value.strip().lower() in ("yes", "true", "1", "on")


def split_users(value):
    return [t for t in re.split(r'[,\s"]+', value) if t]


class ConfFile:
    def __init__(self, path):
        self.path = os.path.realpath(path)
        with open(self.path, newline="", **ENC) as f:
            self.original = f.read()
        self.entries = []
        self._parse()

    def _parse(self):
        section, buf = None, ""
        for line in self.original.splitlines(True):
            buf += line
            stripped = line.strip()
            if stripped.endswith("\\") and not stripped.startswith(("#", ";")):
                continue
            text = re.sub(r"\\\s*\n", " ", buf).strip()
            entry = {"raw": buf, "type": "raw", "section": section}
            m = re.match(r"^\[([^\]]+)\]", text)
            if m:
                section = m.group(1).strip()
                entry.update(type="section", section=section)
            elif text and text[0] not in "#;" and "=" in text:
                key, value = text.split("=", 1)
                entry.update(type="param", key=norm(key), value=value.strip())
            self.entries.append(entry)
            buf = ""
        if buf:
            self.entries.append({"raw": buf, "type": "raw", "section": section})

    def text(self):
        return "".join(e["raw"] for e in self.entries)

    def headers(self, name):
        return [i for i, e in enumerate(self.entries)
                if e["type"] == "section" and e["section"].lower() == name.lower()]

    def span(self, name):
        start = self.headers(name)[0]
        end = start + 1
        while end < len(self.entries) and self.entries[end]["type"] != "section":
            end += 1
        return start, end

    @staticmethod
    def _separate(entry):
        """Is this an include that does not belong to the share above it, but
        brings its own sections? Files with bare parameters do belong to it."""
        if entry["type"] != "param" or entry["key"] != "include" or "%" in entry["value"]:
            return False
        try:
            inner = ConfFile(entry["value"]).entries
        except OSError:
            return True
        first = next((e for e in inner if e["type"] == "section"
                      or e["type"] == "param" and e["key"] != "include"), None)
        return first is None or first["type"] == "section"

    def _ensure_newline(self, index):
        if index >= 0 and not self.entries[index]["raw"].endswith("\n"):
            self.entries[index]["raw"] += "\n"

    def set_fields(self, name, fields):
        """fields: field -> text or None (remove the parameter)."""
        for field, value in fields.items():
            start, end = self.span(name)
            hits = [i for i in range(start + 1, end)
                    if self.entries[i]["type"] == "param"
                    and ALIASES.get(self.entries[i]["key"], ("",))[0] == field]
            new = None
            if value is not None:
                new = {"type": "param", "section": name, "key": norm(WRITE_AS[field]),
                       "value": value, "raw": "    %s = %s\n" % (WRITE_AS[field], value)}
            if hits:
                pos = hits[0]
                for i in reversed(hits):
                    del self.entries[i]
            else:
                # An include with sections of its own ends the share for Samba
                end = next((i for i in range(start, end) if self._separate(self.entries[i])), end)
                params = [i for i in range(start, end) if self.entries[i]["type"] != "raw"]
                pos = params[-1] + 1
            if new:
                self._ensure_newline(pos - 1)
                self.entries.insert(pos, new)

    def add_section(self, name):
        if self.entries:
            self._ensure_newline(len(self.entries) - 1)
        self.entries.append({"type": "raw", "section": None, "raw": "\n"})
        self.entries.append({"type": "section", "section": name, "raw": "[%s]\n" % name})

    def delete_section(self, name):
        start, end = self.span(name)
        # comments right before the next section belong to that section
        keep = end
        while end < len(self.entries) and keep > start + 1:
            e = self.entries[keep - 1]
            if e["type"] == "raw" and e["raw"].strip():
                keep -= 1
            else:
                break
        # Includes with sections of their own stay, together with the comments above them
        stay, above = [], []
        for e in self.entries[start + 1:keep]:
            if e["type"] == "raw":
                above.append(e)
            else:
                if self._separate(e):
                    stay += above + [e]
                above = []
        self.entries[start:keep] = stay


class SmbConf:
    """smb.conf together with all included files."""

    def __init__(self, main):
        self.files, self.skipped = [], []
        self._load(main)
        self.main = self.files[0]

    def _load(self, path, depth=0):
        real = os.path.realpath(path)
        if depth > 5 or any(f.path == real for f in self.files):
            return
        if depth and not os.path.isfile(real):
            return
        conf = ConfFile(real)
        self.files.append(conf)
        for e in list(conf.entries):
            if e["type"] == "param" and e["key"] == "include":
                if "%" in e["value"]:
                    self.skipped.append(e["value"])
                else:
                    self._load(e["value"], depth + 1)

    def locate(self, name):
        return [f for f in self.files for _ in f.headers(name)]

    def shares(self):
        result, order = {}, []
        for conf in self.files:
            for e in conf.entries:
                if e["type"] == "section" and e["section"].lower() not in SPECIAL:
                    low = e["section"].lower()
                    if low not in result:
                        order.append(low)
                        result[low] = dict(DEFAULTS, name=e["section"], file=conf.path,
                                           other=[], editable=True, count=0)
                    result[low]["count"] += 1
                    if result[low]["count"] > 1:
                        result[low]["editable"] = False
                elif e["type"] == "param" and e["section"]:
                    share = result.get(e["section"].lower())
                    if share is None:
                        continue
                    field, invert = ALIASES.get(e["key"], (None, False))
                    if field is None:
                        share["other"].append(e["raw"].strip())
                    elif field in BOOLS:
                        share[field] = to_bool(e["value"]) != invert
                    elif field == "valid_users":
                        share[field] = split_users(e["value"])
                    else:
                        share[field] = e["value"].strip().strip('"')
        for share in result.values():
            del share["count"]
        return [result[k] for k in order]

    def global_value(self, key, default=""):
        value = default
        for conf in self.files:
            for e in conf.entries:
                if e["type"] == "param" and e["key"] == norm(key) and \
                        (e["section"] or "global").lower() == "global":
                    value = e["value"]
        return value

    def changed(self):
        return [f for f in self.files if f.text() != f.original]
