#!/usr/bin/env python3
"""Builds dist/zapnas-<version>.update from the nasgui/ folder."""
import json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "nasgui")
sys.path.insert(0, SRC)
sys.dont_write_bytecode = True
import updater


def build():
    files = {}
    for base in ("", "static"):
        for name in sorted(os.listdir(os.path.join(SRC, base))):
            rel = os.path.join(base, name)
            if os.path.isfile(os.path.join(SRC, rel)):
                with open(os.path.join(SRC, rel), encoding="utf-8", newline="") as f:
                    files[rel] = f.read()
    version = re.search(r'^VERSION = "(.+)"', files["nasgui.py"], re.M).group(1)
    return pack(version, files)


def pack(version, files):
    return {"format": updater.FORMAT, "version": version,
            "sha256": updater.digest(version, files), "files": files}


if __name__ == "__main__":
    package = build()
    updater.validate(package)
    path = os.path.join(ROOT, "dist", "zapnas-%s.update" % package["version"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(package, f)
    print(path)
