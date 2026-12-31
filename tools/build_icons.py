#!/usr/bin/env python3
"""Writes nasgui/icons.py: the "Z" from docs/icon.svg as PNG images for phone home screens.

Only needed when the icon changes. Requires Pillow on the development machine.
"""
import base64, io, os, re, textwrap
from PIL import Image, ImageDraw
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIZES = (180, 192, 512)
GLYPH = 0.6  # width of the letter; phones cut the icon to a circle or rounded square


def outline(path):
    """Points of an SVG path made of M, L, Q and Z."""
    points = []
    for cmd, args in re.findall(r"([MLQZ])([^MLQZ]*)", path):
        n = [float(x) for x in re.findall(r"-?[\d.]+", args)]
        if cmd == "Q":
            (x0, y0), (x1, y1, x2, y2) = points[-1], n
            points += [((1 - t) ** 2 * x0 + 2 * t * (1 - t) * x1 + t * t * x2,
                        (1 - t) ** 2 * y0 + 2 * t * (1 - t) * y1 + t * t * y2) for t in (i / 12 for i in range(1, 13))]
        elif cmd != "Z":
            points.append(tuple(n))
    return points


def png(points, background, color, size):
    xs, ys = zip(*points)
    big = size * 8
    scale = big * GLYPH / (max(xs) - min(xs))
    dx, dy = (big / 2 - scale * (max(v) + min(v)) / 2 for v in (xs, ys))
    mask = Image.new("L", (big, big))
    ImageDraw.Draw(mask).polygon([(x * scale + dx, y * scale + dy) for x, y in points], fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    image = Image.composite(Image.new("RGB", mask.size, color), Image.new("RGB", mask.size, background), mask)
    out = io.BytesIO()
    image.quantize(32).save(out, "PNG", optimize=True)
    return out.getvalue()


if __name__ == "__main__":
    with open(os.path.join(ROOT, "docs", "icon.svg"), encoding="utf-8") as f:
        svg = f.read()
    background, color = re.findall(r'fill="(#\w{6})"', svg)
    points = outline(re.search(r' d="([^"]+)"', svg).group(1))
    text = '"""Home screen icons as PNG, base64. Written by tools/build_icons.py, do not edit."""\nPNG = {\n'
    for size in SIZES:
        data = base64.b64encode(png(points, background, color, size)).decode()
        text += "    %d: (\n%s),\n" % (size, "\n".join('        "%s"' % line for line in textwrap.wrap(data, 108)))
    with open(os.path.join(ROOT, "nasgui", "icons.py"), "w", encoding="utf-8") as f:
        f.write(text + "}\n")
