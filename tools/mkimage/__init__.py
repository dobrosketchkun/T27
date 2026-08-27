"""mkimage — build a bootable disk from a kernel and a set of programs.

The layout is spec/filesystem.toml version 2: the kernel where the ROM expects
a .texe payload, a superblock, a sector table, and then data. Nothing after the
superblock is at a fixed place — the kernel reads where everything is from it,
so this file and the kernel agree on one sector number and no more.

Files are chains through the sector table, so what mkimage lays out here is the
same shape the kernel creates at run time. A disk built by this tool and a disk
grown by the running system are not two formats.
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


def _words(values: list[int]) -> bytes:
    return b"".join(_word_bytes(v) for v in values)


def _trit(word: int, index: int, value: int) -> int:
    """Set one trit of a word, the way MODE is built."""
    return word + value * 3**index


def directory_entry(
    name: str, start: int, length: int, kind: int, runnable: bool = False, when: int = 0
) -> bytes:
    if len(name) > isa.DIR_NAME_WORDS:
        raise ImageError(f"{name!r} is longer than {isa.DIR_NAME_WORDS} characters")
    if not name or "/" in name:
        raise ImageError(f"{name!r} is not a name")
    entry = [0] * isa.DIR_ENTRY_WORDS
    for i, c in enumerate(name):
        entry[i] = ord(c)
    # Readable and writable always; runnable only if it is a program. A trit
    # each, so "refused" and "nobody has said" are different answers.
    mode = _trit(0, isa.PERM_READ, 1)
    mode = _trit(mode, isa.PERM_WRITE, 1)
    mode = _trit(mode, isa.PERM_EXECUTE, 1 if runnable else -1)
    entry[isa.DIR_OFF_KIND // 3] = kind
    entry[isa.DIR_OFF_MODE // 3] = mode
    entry[isa.DIR_OFF_START // 3] = start
    entry[isa.DIR_OFF_LENGTH // 3] = length
    entry[isa.DIR_OFF_CREATED // 3] = when
    entry[isa.DIR_OFF_MODIFIED // 3] = when
    entry[isa.DIR_OFF_LINKS // 3] = 1
    return _words(entry)


def _free_entry() -> bytes:
    return _words([0] * isa.DIR_ENTRY_WORDS)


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


class _Disk:
    """Sectors and their table entries, laid out the way the kernel would."""

    def __init__(self) -> None:
        self.sectors: dict[int, bytes] = {}
        self.table = [isa.TABLE_FREE] * isa.SECTORS
        # Everything up to the first data sector belongs to the kernel, the
        # superblock and the table itself, and may never be handed out.
        for s in range(isa.FIRST_DATA_SECTOR):
            self.table[s] = isa.TABLE_RESERVED
        self.next_free = isa.FIRST_DATA_SECTOR

    def put(self, sector: int, data: bytes) -> None:
        if len(data) != _sector_bytes():
            raise ImageError(f"sector {sector} is {len(data)} bytes, not {_sector_bytes()}")
        self.sectors[sector] = data

    def chain(self, data: bytes) -> int:
        """Write data as a chain of sectors. Returns the first one."""
        padded = _pad_to_sector(data) or b"\0" * _sector_bytes()
        count = len(padded) // _sector_bytes()
        first = self.next_free
        if first + count > isa.SECTORS:
            raise ImageError("the disk is full")
        for i in range(count):
            sector = first + i
            self.put(sector, padded[i * _sector_bytes() : (i + 1) * _sector_bytes()])
            # The sign of the entry says whether the file goes on, so the last
            # sector needs no separate end marker anywhere else.
            self.table[sector] = isa.TABLE_LAST if i == count - 1 else sector + 1
        self.next_free = first + count
        return first

    def render(self, kernel: bytes, root: int) -> bytes:
        boot = _sectored(kernel)
        used = len(boot) // _sector_bytes()
        if used > isa.SUPERBLOCK_SECTOR:
            raise ImageError(
                f"the kernel needs {used} sectors but the superblock is fixed at "
                f"{isa.SUPERBLOCK_SECTOR}"
            )
        for i in range(used):
            self.put(i, boot[i * _sector_bytes() : (i + 1) * _sector_bytes()])

        superblock = [0] * isa.SECTOR_WORDS
        superblock[isa.SUPER_OFF_MAGIC // 3] = isa.SUPER_MAGIC
        superblock[isa.SUPER_OFF_VERSION // 3] = isa.SUPER_VERSION
        superblock[isa.SUPER_OFF_SECTORS // 3] = isa.SECTORS
        superblock[isa.SUPER_OFF_TABLE // 3] = isa.TABLE_SECTOR
        superblock[isa.SUPER_OFF_TABLE_SECTORS // 3] = isa.TABLE_SECTORS
        superblock[isa.SUPER_OFF_DATA // 3] = isa.FIRST_DATA_SECTOR
        superblock[isa.SUPER_OFF_ROOT // 3] = root
        # Built, never mounted. The kernel writes DIRTY when it mounts and
        # CLEAN when it lets go, so a disk that still says DIRTY was
        # interrupted and gets checked.
        superblock[isa.SUPER_OFF_STATE // 3] = isa.STATE_FRESH
        self.put(isa.SUPERBLOCK_SECTOR, _words(superblock))

        for i in range(isa.TABLE_SECTORS):
            first = i * isa.SECTOR_WORDS
            self.put(
                isa.TABLE_SECTOR + i,
                _words(self.table[first : first + isa.SECTOR_WORDS]),
            )

        # Every sector, not merely the ones with something in them: the
        # superblock tells the kernel how many there are, and a kernel that
        # allocates sector 2000 must find sector 2000 under the head.
        blank = b"\0" * _sector_bytes()
        return b"".join(self.sectors.get(s, blank) for s in range(isa.SECTORS))


def build(kernel: bytes, programs: list[tuple[str, bytes]]) -> bytes:
    """A .timg: the kernel, a superblock, a sector table, then files."""
    disk = _Disk()

    # The root directory is a file, so it needs its size before anything can go
    # in it -- but the files have to be placed before the directory can name
    # where they landed. Reserve its sectors first, fill them in after.
    per_sector = isa.DIR_ENTRIES_PER_SECTOR
    dir_sectors = max(1, -(-(len(programs) + 2) // per_sector))   # + "." and ".."
    root = disk.next_free
    disk.next_free += dir_sectors
    for i in range(dir_sectors):
        sector = root + i
        disk.table[sector] = isa.TABLE_LAST if i == dir_sectors - 1 else sector + 1

    # "." and ".." come first and are ordinary entries. The root's parent is
    # the root, so walking up from anywhere terminates, and getcwd is a walk
    # up through them rather than a string the kernel has to remember.
    entries = bytearray()
    entries += directory_entry(".", root, 0, isa.KIND_DIRECTORY)
    entries += directory_entry("..", root, 0, isa.KIND_DIRECTORY)
    for name, data in programs:
        padded = _sectored(data)
        start = disk.chain(padded)
        entries += directory_entry(
            name,
            start,
            len(padded) // 2 // isa.TRYTES_PER_WORD,
            isa.KIND_FILE,
            runnable=True,
        )
    for _ in range(dir_sectors * per_sector - len(programs) - 2):
        entries += _free_entry()

    for i in range(dir_sectors):
        disk.put(root + i, bytes(entries)[i * _sector_bytes() : (i + 1) * _sector_bytes()])

    return disk.render(kernel, root)


def build_from_paths(kernel: Path, programs: list[tuple[str, Path]]) -> bytes:
    return build(
        kernel.read_bytes(),
        [(name, path.read_bytes()) for name, path in programs],
    )
