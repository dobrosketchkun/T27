"""Read text back off a screenshot.

The guest draws characters into pixels; this turns them back into characters,
by matching each cell against the glyph that would have produced it. It is what
lets a graphical session be checked as exactly as a piped one -- without it,
testing the screen means looking at the screen.

Selected text is drawn with ink and paper swapped, so each cell is matched both
ways round and the better fit wins.
"""

from __future__ import annotations

import pathlib

from . import parse


def _trit(word: int, index: int) -> int:
    for _ in range(index):
        r = word % 3
        if r > 1:
            r -= 3
        word = (word - r) // 3
    r = word % 3
    return r - 3 if r > 1 else r


def _ppm(path: pathlib.Path) -> tuple[int, int, bytes]:
    raw = path.read_bytes()
    if not raw.startswith(b"P6"):
        raise ValueError(f"{path} is not a binary PPM")
    parts = raw.split(b"\n", 3)
    width, height = (int(n) for n in parts[1].split())
    return width, height, parts[3]


def read(screenshot: str | pathlib.Path, font: str | pathlib.Path, scale: int = 2) -> list[str]:
    """The lines of text on a screenshot, trailing blanks removed."""
    screenshot, font = pathlib.Path(screenshot), pathlib.Path(font)
    width, height, pixels = _ppm(screenshot)
    metrics, glyphs = parse(font.read_text(encoding="utf-8"), str(font))

    cell_w = metrics["advance"] * scale
    cell_h = metrics["line"] * scale
    points = [
        (x * scale, y * scale)
        for y in range(metrics["height"])
        for x in range(metrics["width"])
    ]
    masks = [
        {
            (x * scale, y * scale)
            for y, word in enumerate(rows)
            for x in range(metrics["width"])
            if _trit(word, x) > 0
        }
        for rows in glyphs
    ]
    everything = set(points)

    def lit(x: int, y: int) -> bool:
        i = (y * width + x) * 3
        return (pixels[i] + pixels[i + 1] + pixels[i + 2]) / 3 > 120

    out: list[str] = []
    for line in range(height // cell_h):
        text = ""
        for column in range(width // cell_w):
            ox, oy = column * cell_w, line * cell_h
            here = {(x, y) for x, y in points if lit(ox + x, oy + y)}
            inverted = everything - here
            best, score = 32, -1
            for i, mask in enumerate(masks):
                for shape in (here, inverted):
                    agree = len(mask & shape) + len(everything) - len(mask | shape)
                    if agree > score:
                        score, best = agree, i + metrics["first"]
            text += chr(best)
        out.append(text.rstrip())
    while out and not out[-1]:
        out.pop()
    return out
