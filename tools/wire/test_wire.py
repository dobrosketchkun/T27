"""What the host end of the wire must get right.

The frame format is the one contract in this project whose two parties are
different machines. These tests hold this end to it without needing the other
end running -- the round trip against a real machine is `do.py network`.
"""

from __future__ import annotations

import random

import pytest

import wire
from tas.generated import isa

WORD_MAX = (3**isa.TRITS_PER_WORD - 1) // 2


def test_a_tryte_is_nine_trits():
    """The mistake this module exists to stop making twice.

    Encoding with six trits to a tryte produces frames that are right for small
    numbers and wrong for everything above a few hundred -- so it looks like a
    network that drops some frames and not others.
    """
    assert wire.TRYTE_VALUES == 3**9
    assert wire.word_trytes(500) == [500, 0, 0]
    assert wire.word_trytes(19683) == [0, 1, 0]


@pytest.mark.parametrize("value", [0, 1, -1, 209, 500, 9841, -9841, 19683, WORD_MAX, -WORD_MAX])
def test_words_survive_the_wire(value):
    assert wire.bytes_to_words(wire.words_to_bytes([value])) == [value]


def test_every_word_survives_the_wire():
    numbers = [random.randint(-WORD_MAX, WORD_MAX) for _ in range(2000)]
    assert wire.bytes_to_words(wire.words_to_bytes(numbers)) == numbers


def test_a_frame_reads_back_as_it_was_built():
    payload = [1, 2, 3, 400, -5]
    raw = wire.build_frame((11, 0), (22, 0), 100, isa.MOVE_PORT, payload)
    frame = wire.read_frame(raw)
    assert frame["source"] == (22, 0)
    assert frame["from_port"] == 100
    assert frame["to_port"] == isa.MOVE_PORT
    assert frame["payload"] == payload


def test_a_bent_frame_is_refused():
    """The same tests the guest applies, so neither end is the lenient one."""
    raw = bytearray(wire.build_frame((11, 0), (22, 0), 100, 7, [1, 2, 3]))
    # Change a payload word without changing the checksum.
    spoiled = wire.bytes_to_words(bytes(raw))
    spoiled[isa.FRAME_HEADER_WORDS] += 1
    assert wire.read_frame(wire.words_to_bytes(spoiled)) is None
    assert wire.read_frame(b"") is None
    assert wire.read_frame(bytes(6)) is None


def test_text_is_a_word_a_character():
    assert wire.text_to_words("hi") == [104, 105, 0]
    assert wire.words_to_text([104, 105, 0, 33]) == "hi"


def test_a_host_file_is_a_word_a_byte():
    raw = bytes(range(256))
    assert wire.host_bytes_to_words(raw) == list(raw)
    assert wire.words_to_host_bytes(list(raw)) == raw


def test_text_above_a_byte_comes_back_as_utf8():
    """A machine holds a character a word, and above 255 that is not a byte."""
    assert wire.words_to_host_bytes([ord("é"), ord("あ")]) == "éあ".encode("utf-8")
