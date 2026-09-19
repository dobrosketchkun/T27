"""The installed font is bounded native data, not a host rendering service."""
from pathlib import Path

from mkimage import _word_at
from tas.generated import isa


def test_installed_ui_font():
    raw = (Path(__file__).resolve().parents[2] / "sw/font/ui.ufont").read_bytes()
    assert len(raw) % 6 == 0
    words = [_word_at(raw, i) for i in range(len(raw) // 6)]
    assert words[:6] == [isa.UFONT_MAGIC, isa.UFONT_VERSION, isa.UFONT_STYLES,
                         isa.UFONT_FIRST, isa.UFONT_COUNT, len(words)]
    for style in range(isa.UFONT_STYLES):
        height, table, size = words[6 + style * 3:9 + style * 3]
        assert 0 < size <= height <= isa.UFONT_CELL
        assert 6 + isa.UFONT_STYLES * 3 <= table < len(words) - isa.UFONT_COUNT * 3
        advances = []
        for character in range(isa.UFONT_COUNT):
            advance, width, offset = words[table + character * 3:table + character * 3 + 3]
            assert 0 < advance <= width <= isa.UFONT_CELL
            advances.append(advance)
            coverage = []
            for _ in range(height):
                row = []
                while words[offset]:
                    run, alpha = divmod(words[offset], 27)
                    assert 0 < run <= width
                    row.extend([alpha] * run)
                    offset += 1
                offset += 1
                assert len(row) == width
                coverage.extend(row)
            if character + isa.UFONT_FIRST == ord("A"):
                assert 0 in coverage and 26 in coverage
                assert any(0 < alpha < 26 for alpha in coverage)
        if style == 3:
            assert height == 20 and set(advances) == {12}
        else:
            assert advances[ord("i") - isa.UFONT_FIRST] < advances[ord("W") - isa.UFONT_FIRST]
