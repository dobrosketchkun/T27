"""tfont — compile a font written as pictures into a .tfont.

The source is the glyphs drawn out, because a font is a drawing and a table of
hexadecimal is not reviewable. `#` is ink, `.` is paper, and a space is the
third trit: nothing here, leave what was underneath.

    width 5
    height 8
    advance 6
    line 10
    first 32

    # 65 A
    .###.
    #...#
    #...#
    #####
    #...#
    #...#
    #...#
    .....

Glyphs run in codepoint order from `first`, with no gaps.
"""

from __future__ import annotations

from pathlib import Path

from tas.generated import isa


class FontError(Exception):
    pass


PIXELS = {"#": isa.TFONT_INK, ".": isa.TFONT_PAPER, " ": isa.TFONT_TRANSPARENT}


def _word_bytes(value: int) -> bytes:
    out = bytearray()
    v = value
    for _ in range(isa.TRYTES_PER_WORD):
        modulus = 3**isa.TRITS_PER_TRYTE
        r = v % modulus
        if r > (modulus - 1) // 2:
            r -= modulus
        out += int(r).to_bytes(2, "little", signed=True)
        v = (v - r) // modulus
    return bytes(out)


def parse(text: str, where: str = "<font>") -> tuple[dict, list[list[int]]]:
    """Metrics, and one list of row-words per glyph."""
    metrics: dict[str, int] = {}
    glyphs: list[list[int]] = []
    rows: list[str] = []
    expecting: int | None = None

    def finish(line_number: int) -> None:
        nonlocal rows, expecting
        if expecting is None:
            return
        if len(rows) != metrics["height"]:
            raise FontError(
                f"{where}:{line_number}: glyph {expecting} has {len(rows)} rows, "
                f"not {metrics['height']}"
            )
        first = metrics["first"] + len(glyphs)
        if expecting != first:
            raise FontError(
                f"{where}:{line_number}: glyph {expecting} where {first} was expected; "
                "they run in order with no gaps"
            )
        glyphs.append([_row_word(r, where, line_number, metrics["width"]) for r in rows])
        rows = []
        expecting = None

    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        # `;` comments, as in .tasm. `#` cannot: it is ink.
        if line.lstrip().startswith(";"):
            continue
        if line.startswith("#") and len(line.split()) >= 2 and line[1:].strip()[0].isdigit():
            finish(number)
            expecting = int(line[1:].split()[0])
            continue
        if not line:
            continue
        head = line.split()
        if expecting is None:
            if len(head) != 2 or head[0] not in (
                "width", "height", "advance", "line", "first",
            ):
                raise FontError(f"{where}:{number}: expected a metric or a glyph, found {line!r}")
            metrics[head[0]] = int(head[1])
            continue
        rows.append(raw)
    finish(len(text.splitlines()) + 1)

    for key in ("width", "height", "advance", "line", "first"):
        if key not in metrics:
            raise FontError(f"{where}: no {key}")
    if not glyphs:
        raise FontError(f"{where}: no glyphs")
    return metrics, glyphs


def _row_word(row: str, where: str, number: int, width: int) -> int:
    row = row[:width].ljust(width)
    total = 0
    for x, c in enumerate(row):
        if c not in PIXELS:
            raise FontError(f"{where}:{number}: {c!r} is not '#', '.' or a space")
        total += PIXELS[c] * 3**x
    return total


def compile_font(text: str, where: str = "<font>") -> bytes:
    metrics, glyphs = parse(text, where)
    header = [
        isa.TFONT_MAGIC,
        isa.TFONT_VERSION,
        metrics["width"],
        metrics["height"],
        metrics["advance"],
        metrics["line"],
        metrics["first"],
        len(glyphs),
    ]
    words = header + [word for glyph in glyphs for word in glyph]
    return b"".join(_word_bytes(w) for w in words)


def compile_path(path: Path) -> bytes:
    return compile_font(path.read_text(encoding="utf-8"), str(path))
