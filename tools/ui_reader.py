"""Verify proportional guest text directly in screenshots, using the native asset.

This is test tooling. The running machine has its own font decoder and renderer.
"""
from functools import lru_cache
from pathlib import Path

from PIL import Image
from mkimage import _word_at


@lru_cache(maxsize=1)
def font_words():
    raw = (Path(__file__).resolve().parents[1] / "sw/font/ui.ufont").read_bytes()
    return [_word_at(raw, i) for i in range(len(raw) // 6)]


def coverage(text, style=0):
    words = font_words()
    height, table, _ = words[6 + style * 3:9 + style * 3]
    glyphs = []
    for c in text:
        code = ord(c) if 32 <= ord(c) < 256 else 63
        advance, width, offset = words[table + (code - 32) * 3:table + (code - 32) * 3 + 3]
        rows = []
        for y in range(height):
            row = []
            while words[offset]:
                count, alpha = divmod(words[offset], 27)
                row.extend([alpha] * count)
                offset += 1
            offset += 1
            assert len(row) == width
            rows.append(row[:advance] + [0] * max(0, advance - width))
        glyphs.append(rows)
    return [sum((g[y] for g in glyphs), []) for y in range(height)]


def locate(path, text, area=None, style=0, ink=(38, 50, 71)):
    """Return the actual text origin, or None. Match foreground and blank pixels.

    A candidate's background is sampled from the blank font margin, so selected
    rows and button surfaces can be verified without assuming their paper colour.
    """
    image = Image.open(path).convert("RGB")
    x0, y0, width, height = area or (0, 0, *image.size)
    pattern = coverage(text, style)
    ph, pw = len(pattern), len(pattern[0])
    points = [(x, y, alpha) for y, row in enumerate(pattern) for x, alpha in enumerate(row)]
    anchors = [(x, y) for x, y, alpha in points if alpha == 26]
    if not anchors:
        raise ValueError("text needs a fully covered foreground pixel")
    ax, ay = anchors[len(anchors) // 2]
    bx, by = next((x, y) for x, y, alpha in points if alpha == 0)
    pixels = image.load()
    samples = points[::max(1, len(points) // 24)]
    for y in range(max(0, y0), min(image.height - ph + 1, y0 + height - ph + 1)):
        for x in range(max(0, x0), min(image.width - pw + 1, x0 + width - pw + 1)):
            actual_ink = pixels[x + ax, y + ay]
            if max(abs(a-b) for a,b in zip(actual_ink, ink)) > 2:
                continue
            paper = pixels[x + bx, y + by]
            shades = [tuple(round((a * alpha + b * (26-alpha)) / 26)
                       for a,b in zip(actual_ink, paper)) for alpha in range(27)]
            if any(max(abs(a-b) for a,b in zip(pixels[x+dx, y+dy], shades[alpha])) > 3
                   for dx,dy,alpha in samples):
                continue
            if all(max(abs(a-b) for a,b in zip(pixels[x+dx, y+dy], shades[alpha])) <= 3
                   for dx,dy,alpha in points):
                return x, y
    return None
