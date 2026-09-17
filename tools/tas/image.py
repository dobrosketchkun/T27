"""Turning assembled memory into the files the machine loads.

Formats come from spec/formats.toml through generated/isa.py, so no offset or
magic number is written twice.
"""

from __future__ import annotations

from . import ternary as t
from .generated import isa


class ImageError(Exception):
    pass


def _pack(trytes: list[int]) -> bytes:
    out = bytearray()
    for tryte in trytes:
        out += int(tryte).to_bytes(2, "little", signed=True)
    return bytes(out)


def _spread(memory: dict[int, int]) -> tuple[int, list[int]]:
    """The contiguous span of assembled memory, and where it starts."""
    if not memory:
        return 0, []
    low, high = min(memory), max(memory)
    if low < 0:
        raise ImageError("code was placed at a negative address (device space)")
    return low, [memory.get(a, 0) for a in range(low, high + 1)]


def to_image(memory: dict[int, int]) -> bytes:
    """A flat image: little-endian i16 per tryte, starting at address 0.

    What the ROM is, since nothing exists to parse a header at the moment the
    ROM runs.
    """
    if not memory:
        return b""
    if min(memory) < 0:
        raise ImageError("code was placed at a negative address (device space)")
    return _pack([memory.get(a, 0) for a in range(max(memory) + 1)])


def _word_trytes(value: int) -> list[int]:
    trits = t.to_trits(value, isa.TRITS_PER_WORD)
    return [
        t.from_trits(trits[i * isa.TRITS_PER_TRYTE : (i + 1) * isa.TRITS_PER_TRYTE])
        for i in range(isa.TRYTES_PER_WORD)
    ]


def to_texe(memory: dict[int, int], entry: int) -> bytes:
    """Header then payload. The header records the ISA version this was built
    against, so a stale binary is refused rather than executed under a changed
    opcode table."""
    load, payload = _spread(memory)
    header = [0] * (isa.TEXE_HEADER_WORDS * isa.TRYTES_PER_WORD)

    def put(field: str, value: int) -> None:
        at = isa.TEXE_FIELDS[field] * isa.TRYTES_PER_WORD
        header[at : at + isa.TRYTES_PER_WORD] = _word_trytes(value)

    put("MAGIC", isa.TEXE_MAGIC)
    put("VERSION_MAJOR", isa.VERSION_MAJOR)
    put("VERSION_MINOR", isa.VERSION_MINOR)
    put("LOAD", load)
    put("ENTRY", entry)
    put("LENGTH", len(payload))
    put("ABI_MAJOR", isa.API_MAJOR)
    put("ABI_MINOR", isa.API_MINOR)
    return _pack(header) + _pack(payload)


def read_texe_header(image: bytes) -> dict[int, int]:
    """Field name to value, for tools that inspect an executable."""
    trytes = [int.from_bytes(image[i : i + 2], "little", signed=True) for i in range(0, len(image), 2)]
    out = {}
    for name, word in isa.TEXE_FIELDS.items():
        at = word * isa.TRYTES_PER_WORD
        chunk = trytes[at : at + isa.TRYTES_PER_WORD]
        trits: list[int] = []
        for tryte in chunk:
            trits += t.to_trits(tryte, isa.TRITS_PER_TRYTE)
        out[name] = t.from_trits(trits)
    return out


def to_timg(texe: bytes) -> bytes:
    """A bootable disk: the header alone in sector 0, payload from sector 1.

    Wasting most of a sector keeps the boot ROM to about twenty instructions,
    which is a good trade for the only code that runs before anything else
    exists to debug it.
    """
    sector_bytes = isa.SECTOR_TRYTES * 2
    header = texe[: isa.TEXE_HEADER_TRYTES * 2]
    payload = texe[isa.TEXE_HEADER_TRYTES * 2 :]

    def pad(chunk: bytes) -> bytes:
        short = (-len(chunk)) % sector_bytes
        return chunk + b"\0" * short

    return pad(header) + pad(payload)
