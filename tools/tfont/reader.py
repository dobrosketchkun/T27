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


def read(
    screenshot: str | pathlib.Path,
    font: str | pathlib.Path,
    scale: int = 2,
    margin: int = 12,
    at: tuple[int, int] | None = None,
    size: tuple[int, int] | None = None,
    smooth: bool = True,
) -> list[str]:
    """The lines of text on a screenshot, trailing blanks removed.

    `at` and `size` read a console that lives inside a window. Without them the
    whole screen is one console, centred, which is what E8 had.

    `margin` mirrors the console's: it keeps at least that much clear on every
    side and centres what is left over, so the two halves of the margin are
    equal. The number itself lives in sw/kernel/screen.t27; this only has to
    apply the same rule to find where the grid begins.
    """
    screenshot, font = pathlib.Path(screenshot), pathlib.Path(font)
    width, height, pixels = _ppm(screenshot)
    metrics, glyphs = parse(font.read_text(encoding="utf-8"), str(font))

    cell_w = metrics["advance"] * scale
    cell_h = metrics["line"] * scale
    if at is None:
        columns = max(0, (width - margin * 2) // cell_w)
        rows = max(0, (height - margin * 2) // cell_h)
        left = (width - columns * cell_w) // 2
        top = (height - rows * cell_h) // 2
    else:
        # A console inside a window: the caller says where it starts and how
        # many cells it holds, because only the compositor knows.
        left, top = at
        columns, rows = size or (
            max(0, (width - left) // cell_w),
            max(0, (height - top) // cell_h),
        )
    # Normal desktop text uses the guest's coverage font. Rescue consoles
    # deliberately retain the independently readable bitmap asset.
    from ui_reader import coverage
    points = [(x, y) for y in range(cell_h) for x in range(cell_w)]
    if smooth:
        patterns = [coverage(chr(code), 3) for code in range(32, 256)]
        masks = [sum(1 << i for i, (x, y) in enumerate(points) if pattern[y][x] >= 13)
                 for pattern in patterns]
        first = 32
    else:
        masks = [sum(1 << i for i, (x, y) in enumerate(points)
                     if y // scale < len(shape) and x // scale < metrics["width"]
                     and _trit(shape[y // scale], x // scale) > 0) for shape in glyphs]
        first = metrics["first"]
    everything = (1 << len(points)) - 1

    out: list[str] = []
    for line in range(rows):
        text = ""
        for column in range(columns):
            ox, oy = left + column * cell_w, top + line * cell_h
            brightness = [sum(pixels[((oy+y)*width+ox+x)*3:((oy+y)*width+ox+x)*3+3])
                          for x, y in points]
            threshold = (min(brightness) + max(brightness)) / 2
            here = sum(1 << i for i, value in enumerate(brightness) if value > threshold)
            inverted = everything ^ here
            best, score = 32, len(points) + 1
            for i, mask in enumerate(masks):
                distance = min((mask ^ here).bit_count(), (mask ^ inverted).bit_count())
                if distance < score:
                    score, best = distance, i + first
            text += chr(best)
        out.append(text.rstrip())
    while out and not out[-1]:
        out.pop()
    return out
