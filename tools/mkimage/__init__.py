"""mkimage — build a bootable disk from a kernel and a set of programs.

The layout is spec/filesystem.toml: the kernel where the ROM expects a .texe
payload, a directory at a fixed sector, and files after it. The directory sits
at a fixed place rather than following the kernel so that neither has to know
the other's size — which is what lets a program be added to a disk without
rebuilding the kernel, one of E4's exit criteria.
"""

from __future__ import annotations

from pathlib import Path

from tas.generated import isa


class ImageError(Exception):
    pass


def _sector_bytes() -> int:
    return isa.SECTOR_TRYTES * 2


def _pad_to_sector(data: bytes) -> bytes:
    short = (-len(data)) % _sector_bytes()
    return data + b"\0" * short


def _word_bytes(value: int) -> bytes:
    """One word as three little-endian i16 trytes."""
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


def directory_entry(name: str, sector: int, sectors: int) -> bytes:
    if len(name) > isa.DIR_NAME_WORDS:
        raise ImageError(f"{name!r} is longer than {isa.DIR_NAME_WORDS} characters")
    words = [ord(c) for c in name] + [0] * (isa.DIR_NAME_WORDS - len(name))
    words.append(sector)
    words.append(sectors)
    words.append(0)  # reserved
    return b"".join(_word_bytes(w) for w in words)


def _sectored(texe: bytes) -> bytes:
    """A .texe laid out the way the ROM and the kernel both read one: the
    header alone in the first sector, the payload from the second.

    A raw .texe has the payload 27 trytes into the first sector, which is fine
    for a file and wrong for something read a sector at a time. Every image on
    a disk uses this shape, so the kernel's loader and the boot ROM are the
    same three lines.
    """
    header = texe[: isa.TEXE_HEADER_TRYTES * 2]
    payload = texe[isa.TEXE_HEADER_TRYTES * 2 :]
    return _pad_to_sector(header) + _pad_to_sector(payload)


def build(kernel: bytes, programs: list[tuple[str, bytes]]) -> bytes:
    """A .timg: the kernel, a directory, then the programs."""
    image = bytearray(_sectored(kernel))

    used = len(image) // _sector_bytes()
    if used > isa.DIRECTORY_SECTOR:
        raise ImageError(
            f"the kernel needs {used - isa.KERNEL_SECTOR} sectors but the directory "
            f"is fixed at {isa.DIRECTORY_SECTOR}"
        )
    image += b"\0" * ((isa.DIRECTORY_SECTOR - used) * _sector_bytes())

    # Lay the files out first so the directory can name where they landed.
    entries, files, at = bytearray(), bytearray(), isa.FIRST_FILE_SECTOR
    for name, data in programs:
        padded = _sectored(data)
        count = len(padded) // _sector_bytes()
        entries += directory_entry(name, at, count)
        files += padded
        at += count

    if len(programs) > isa.DIR_ENTRIES_PER_SECTOR:
        raise ImageError(
            f"{len(programs)} programs but the directory holds "
            f"{isa.DIR_ENTRIES_PER_SECTOR}"
        )
    image += _pad_to_sector(bytes(entries))
    image += files
    return bytes(image)


def build_from_paths(kernel: Path, programs: list[tuple[str, Path]]) -> bytes:
    return build(
        kernel.read_bytes(),
        [(name, path.read_bytes()) for name, path in programs],
    )
