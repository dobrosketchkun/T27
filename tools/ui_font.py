"""Prepare the OFL Inter outlines as guest-rendered proportional coverage runs.

Run explicitly when updating the font asset; ordinary builds use the checked-in
native asset. No host font service participates when the machine is running.
"""
from pathlib import Path
import hashlib
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from tas.generated import isa
from mkimage import _words


def compile_font(source: Path) -> bytes:
    data = [isa.UFONT_MAGIC, isa.UFONT_VERSION, isa.UFONT_STYLES,
            isa.UFONT_FIRST, isa.UFONT_COUNT, 0] + [0] * (isa.UFONT_STYLES * isa.UFONT_STYLE_WORDS)
    for style, (size, height) in enumerate(((14, 22), (16, 24), (22, 30), (16, 20))):
        mono = style == 3
        font = ImageFont.truetype(str(source.with_name("NotoSansMono.ttf") if mono else source), size)
        font.set_variation_by_axes([400, 100] if mono else [14, 400])
        table = len(data)
        base = isa.UFONT_HEADER_WORDS + style * isa.UFONT_STYLE_WORDS
        data[base:base + 3] = [height, table, size]
        data += [0] * (isa.UFONT_COUNT * isa.UFONT_ENTRY_WORDS)
        for glyph in range(isa.UFONT_COUNT):
            text = chr(glyph + isa.UFONT_FIRST)
            if 127 <= ord(text) < 160:
                text = "?"
            advance = 12 if mono else max(1, round(font.getlength(text)))
            width = 12 if mono else min(isa.UFONT_CELL, max(advance, font.getbbox(text)[2] + 1))
            canvas = Image.new("L", (width, height))
            ascent, descent = font.getmetrics()
            baseline = (height - ascent - descent) // 2 + ascent
            origin = round((12 - font.getlength(text)) / 2) if mono else 0
            ImageDraw.Draw(canvas).text((origin, baseline), text, font=font,
                                        fill=255, anchor="ls")
            entry = table + glyph * isa.UFONT_ENTRY_WORDS
            data[entry:entry + 3] = [advance, width, len(data)]
            for y in range(height):
                x = 0
                while x < width:
                    alpha = (canvas.getpixel((x, y)) * isa.UFONT_ALPHA + 127) // 255
                    end = x + 1
                    while end < width and (canvas.getpixel((end, y)) * isa.UFONT_ALPHA + 127) // 255 == alpha:
                        end += 1
                    data.append((end - x) * 27 + alpha)
                    x = end
                data.append(0)
    data[5] = len(data)
    return _words(data)


if __name__ == "__main__":
    source = ROOT / "tools/assets/Inter.ttf"
    output = ROOT / "sw/font/ui.ufont"
    output.write_bytes(compile_font(source))
    print(f"{output}: {output.stat().st_size} bytes; source SHA256 {hashlib.sha256(source.read_bytes()).hexdigest()}")
