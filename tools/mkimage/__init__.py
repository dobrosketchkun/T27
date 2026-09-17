"""mkimage — build a bootable disk, and read one back.

The layout is spec/filesystem.toml version 4: the kernel where the ROM expects
a .texe payload, a superblock, a sector table, and then a tree of directories.
Nothing after the superblock is at a fixed place — the kernel reads where
everything is from it, so this file and the kernel agree on one sector number
and no more.

Files are chains through the sector table and directories are files, so what
this lays out is the same shape the kernel makes at run time. A disk built here
and a disk grown by the running system are not two formats, which is what lets
`reinstall` below take a disk somebody has been using, put a freshly built
kernel and freshly built programs on it, and leave their files alone.
"""

from __future__ import annotations

from pathlib import Path

from tas.generated import isa


class ImageError(Exception):
    pass


# A tree is a dict of name -> node.
#   ("dir", {...})            a directory
#   ("file", bytes, runnable) a file, as raw trytes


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


def _word_at(data: bytes, index: int) -> int:
    """Read word `index` of a run of trytes."""
    at = index * isa.TRYTES_PER_WORD * 2
    total = 0
    for j in range(isa.TRYTES_PER_WORD):
        tryte = int.from_bytes(data[at + j * 2 : at + j * 2 + 2], "little", signed=True)
        total += tryte * (3 ** (isa.TRITS_PER_TRYTE * j))
    return total


def _trit(word: int, index: int, value: int) -> int:
    return word + value * 3**index


def _trit_of(word: int, index: int) -> int:
    shifted = word
    for _ in range(index):
        shifted = (shifted - _centred(shifted, 3)) // 3
    return _centred(shifted, 3)


def _centred(value: int, modulus: int) -> int:
    r = value % modulus
    if r > (modulus - 1) // 2:
        r -= modulus
    return r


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
        self.logical_end = isa.SECTORS - isa.JOURNAL_RESERVE
        for s in range(self.logical_end, isa.SECTORS):
            self.table[s] = isa.TABLE_RESERVED
        self.next_free = isa.FIRST_DATA_SECTOR

    def put(self, sector: int, data: bytes) -> None:
        if len(data) != _sector_bytes():
            raise ImageError(f"sector {sector} is {len(data)} bytes, not {_sector_bytes()}")
        self.sectors[sector] = data

    def reserve(self, count: int) -> int:
        """A chain of `count` sectors, whose contents are written later."""
        first = self.next_free
        if first + count > self.logical_end:
            raise ImageError("the disk is full")
        for i in range(count):
            sector = first + i
            # The sign of the entry says whether the file goes on, so the last
            # sector needs no separate end marker anywhere else.
            self.table[sector] = isa.TABLE_LAST if i == count - 1 else sector + 1
        self.next_free = first + count
        return first

    def chain(self, data: bytes) -> int:
        """Write data as a chain of sectors. Returns the first one."""
        padded = _pad_to_sector(data) or b"\0" * _sector_bytes()
        count = len(padded) // _sector_bytes()
        first = self.reserve(count)
        for i in range(count):
            self.put(first + i, padded[i * _sector_bytes() : (i + 1) * _sector_bytes()])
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
        superblock[isa.SUPER_OFF_SECTORS // 3] = self.logical_end
        superblock[isa.SUPER_OFF_JOURNAL // 3] = self.logical_end
        self.put(self.logical_end, _pad_to_sector(_words([isa.JOURNAL_MAGIC, isa.JOURNAL_VERSION, 0, isa.JOURNAL_MAGIC + isa.JOURNAL_VERSION])))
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


def _write_dir(disk: _Disk, tree: dict, parent: int) -> int:
    """Lay a directory out, and everything under it. Returns its first sector.

    Its own sectors are reserved before the children are written, because a
    child's `..` has to name it and its own entries have to name the children.
    """
    per = isa.DIR_ENTRIES_PER_SECTOR
    wanted = 2 + len(tree)  # "." and ".." are ordinary entries
    sectors = max(1, -(-wanted // per))
    first = disk.reserve(sectors)

    rows = [
        directory_entry(".", first, 0, isa.KIND_DIRECTORY),
        directory_entry("..", parent, 0, isa.KIND_DIRECTORY),
    ]
    for name in sorted(tree):
        node = tree[name]
        if node[0] == "dir":
            rows.append(
                directory_entry(name, _write_dir(disk, node[1], first), 0, isa.KIND_DIRECTORY)
            )
        else:
            _, data, runnable = node
            words = len(data) // 2 // isa.TRYTES_PER_WORD
            rows.append(
                directory_entry(name, disk.chain(data), words, isa.KIND_FILE, runnable)
            )
    rows += [_free_entry()] * (sectors * per - len(rows))

    blob = b"".join(rows)
    for i in range(sectors):
        disk.put(first + i, blob[i * _sector_bytes() : (i + 1) * _sector_bytes()])
    return first


def build_tree(kernel: bytes, tree: dict) -> bytes:
    disk = _Disk()
    root = _write_dir(disk, tree, isa.FIRST_DATA_SECTOR)
    # The root's parent is the root, which is what makes walking up from
    # anywhere terminate -- but its own first sector is only known once it has
    # been laid out, so the entry is corrected here rather than guessed at.
    sector = disk.sectors[root]
    fixed = bytearray(sector)
    entry = directory_entry("..", root, 0, isa.KIND_DIRECTORY)
    at = isa.DIR_ENTRY_WORDS * isa.TRYTES_PER_WORD * 2
    fixed[at : at + len(entry)] = entry
    disk.put(root, bytes(fixed))
    return disk.render(kernel, root)


def build(
    kernel: bytes,
    programs: list[tuple[str, bytes]],
    files: list[tuple[str, bytes]] | None = None,
) -> bytes:
    """A .timg: the kernel, a superblock, a sector table, then what goes on it.

    `files` are the ones the build produces that are not programs -- the font
    is one -- so they arrive without the run trit and read like anything else.
    """
    return build_tree(kernel, _system_tree(programs, files, {}))


def _plain(path: str) -> str:
    """`/system` as the disk spells it: a name in the root."""
    return path.lstrip(chr(isa.PATH_SEPARATOR))


SYSTEM = _plain(isa.DIR_SYSTEM)
ADDED = _plain(isa.DIR_ADDED)


def _system_tree(programs, files, rest: dict) -> dict:
    """`rest` with the build's own directory laid over it.

    Everything the build produces goes in one directory, so that the question
    "did this come with the system?" is answered by where a thing is rather
    than by a list somebody has to keep up to date. It is rebuilt whole every
    time, which is why nothing else may live in it.
    """
    tree = dict(rest)
    system: dict = {}
    for name, data in files or []:
        system[name] = ("file", data, False)
    for name, data in programs:
        system[name] = ("file", _sectored(data), True)
    tree[SYSTEM] = ("dir", system)
    tree.setdefault(ADDED, ("dir", {}))
    return tree


def build_from_paths(kernel: Path, programs: list[tuple[str, Path]]) -> bytes:
    return build(
        kernel.read_bytes(),
        [(name, path.read_bytes()) for name, path in programs],
    )


# ─── reading one back ──────────────────────────────────────────────────────


class _Reader:
    """A disk image, read the way the kernel reads one."""

    def __init__(self, image: bytes) -> None:
        self.image = image
        if len(image) < (isa.SUPERBLOCK_SECTOR + 1) * _sector_bytes():
            raise ImageError("too short to hold a superblock")
        sb = self.sector(isa.SUPERBLOCK_SECTOR)
        if _word_at(sb, isa.SUPER_OFF_MAGIC // 3) != isa.SUPER_MAGIC:
            raise ImageError("not a T27 disk")
        version = _word_at(sb, isa.SUPER_OFF_VERSION // 3)
        if version != isa.SUPER_VERSION:
            raise ImageError(f"version {version}, and this tool speaks {isa.SUPER_VERSION}")
        self.total = _word_at(sb, isa.SUPER_OFF_SECTORS // 3)
        journal = _word_at(sb, isa.SUPER_OFF_JOURNAL // 3)
        if journal != self.total or journal <= isa.FIRST_DATA_SECTOR or (journal + isa.JOURNAL_RESERVE) * _sector_bytes() != len(image):
            raise ImageError("invalid required journal bounds")
        header = self.sector(journal)
        count = _word_at(header, 2)
        if (_word_at(header, 0) != isa.JOURNAL_MAGIC or _word_at(header, 1) != isa.JOURNAL_VERSION
                or not 0 <= count <= isa.JOURNAL_CAPACITY
                or _word_at(header, 3) != isa.JOURNAL_MAGIC + isa.JOURNAL_VERSION + 31 * count):
            raise ImageError("invalid required journal header")
        self.table = _word_at(sb, isa.SUPER_OFF_TABLE // 3)
        self.root = _word_at(sb, isa.SUPER_OFF_ROOT // 3)

    def kernel(self) -> bytes:
        """The boot sectors, unread and unchanged.

        Rebuilding a disk means writing every sector out again, and the kernel
        on it belongs to whoever put it there -- `install` is not the command
        that decides which kernel somebody is running.

        Handed back as a plain .texe, because that is what `render` takes: the
        header is alone in the first sector on the disk and 27 trytes into the
        file, so undoing that here is what makes writing it out again give the
        sectors it came from rather than one more.
        """
        boot = self.image[: isa.SUPERBLOCK_SECTOR * _sector_bytes()]
        header = boot[: isa.TEXE_HEADER_TRYTES * 2]
        return header + boot[_sector_bytes() :]

    def sector(self, n: int) -> bytes:
        at = n * _sector_bytes()
        block = self.image[at : at + _sector_bytes()]
        if len(block) != _sector_bytes():
            raise ImageError(f"sector {n} is past the end of the image")
        return block

    def next_of(self, sector: int) -> int:
        holder = self.table + sector // isa.SECTOR_WORDS
        return _word_at(self.sector(holder), sector % isa.SECTOR_WORDS)

    def chain(self, first: int) -> bytes:
        out = bytearray()
        sector, seen = first, set()
        while sector > 0:
            if sector in seen:
                raise ImageError(f"sector {sector} appears twice in one chain")
            seen.add(sector)
            out += self.sector(sector)
            following = self.next_of(sector)
            if following < 0:
                break
            sector = following
        return bytes(out)

    def entries(self, start: int):
        blob = self.chain(start)
        stride = isa.DIR_ENTRY_WORDS * isa.TRYTES_PER_WORD * 2
        for at in range(0, len(blob), stride):
            entry = blob[at : at + stride]
            if len(entry) < stride:
                return
            kind = _word_at(entry, isa.DIR_OFF_KIND // 3)
            if kind == isa.KIND_FREE:
                continue
            name = ""
            for i in range(isa.DIR_NAME_WORDS):
                c = _word_at(entry, i)
                if c == 0:
                    break
                name += chr(c)
            yield name, kind, entry

    def tree(self, start: int | None = None) -> dict:
        out: dict = {}
        for name, kind, entry in self.entries(self.root if start is None else start):
            if name in (".", ".."):
                continue
            first = _word_at(entry, isa.DIR_OFF_START // 3)
            if kind == isa.KIND_DIRECTORY:
                out[name] = ("dir", self.tree(first))
            else:
                length = _word_at(entry, isa.DIR_OFF_LENGTH // 3)
                mode = _word_at(entry, isa.DIR_OFF_MODE // 3)
                runnable = _trit_of(mode, isa.PERM_EXECUTE) > 0
                data = self.chain(first)[: length * isa.TRYTES_PER_WORD * 2]
                out[name] = ("file", data, runnable)
        return out


def read_tree(image: bytes) -> dict:
    """Everything on a disk, as a tree."""
    return _Reader(image).tree()


def from_host_bytes(data: bytes) -> bytes:
    """A file from the host, as this machine stores one.

    A word a byte. This machine has no byte-addressable files -- `read` hands
    over words, and text has been one word a character since E6 -- so a picture
    or anything else binary is one word a byte, and a program reading it takes
    it apart in whatever the format's own units are.

    It costs three trytes where the host used one. The alternative is packing
    bytes into words, which would mean every program that reads a file knowing
    which kind of file it is before it has read it.
    """
    return _words(list(data))


def is_program(data: bytes) -> bool:
    """Does this file start the way the ROM expects a program to?

    The run permission is what makes the kernel willing to load something, and
    setting it on a file that is not a program is how you get a machine that
    faults on a picture. Asked here rather than guessed from a file name.
    """
    if len(data) < isa.TRYTES_PER_WORD * 2:
        return False
    return _word_at(data, isa.TEXE_OFF_MAGIC // isa.TRYTES_PER_WORD) == isa.TEXE_MAGIC


def _require_unselected(image: bytes) -> None:
    # Repacking relocates every chain and directory reference. Never silently
    # discard a live guest boot selection while changing an unrelated file.
    selectors = (isa.BOOT_ACTIVE, isa.BOOT_PREVIOUS, isa.BOOT_CANDIDATE,
                 isa.BOOT_STATE, isa.BOOT_ACTIVE_SYSTEM, isa.BOOT_PREVIOUS_SYSTEM,
                 isa.BOOT_CANDIDATE_SYSTEM, isa.BOOT_RESCUE)
    if any(_word_at(image, offset // isa.TRYTES_PER_WORD) != 0 for offset in selectors):
        raise ImageError("image has guest boot selections; use guest file/package tools or rebuild into a separate image")


def install(old: bytes, name: str, data: bytes, runnable: bool) -> bytes:
    """One file added to a disk, in the directory for added things.

    The point of a separate directory is that this survives: a rebuild replaces
    what the build owns and leaves this alone, so a program installed once is
    installed until somebody removes it.
    """
    _require_unselected(old)
    if not name or chr(isa.PATH_SEPARATOR) in name:
        raise ImageError(f"{name!r} is not a name")
    if len(name) > isa.DIR_NAME_WORDS:
        raise ImageError(f"{name!r} is longer than {isa.DIR_NAME_WORDS} characters")
    reader = _Reader(old)
    tree = reader.tree()
    where = tree.get(ADDED)
    apps = dict(where[1]) if where and where[0] == "dir" else {}
    apps[name] = ("file", _sectored(data) if runnable else data, runnable)
    tree[ADDED] = ("dir", apps)
    return build_tree(reader.kernel(), tree)


def remove(old: bytes, name: str) -> bytes:
    """The other half of install, so that installing one is not a one-way door."""
    _require_unselected(old)
    reader = _Reader(old)
    tree = reader.tree()
    where = tree.get(ADDED)
    apps = dict(where[1]) if where and where[0] == "dir" else {}
    if name not in apps:
        raise ImageError(f"nothing installed is called {name!r}")
    del apps[name]
    tree[ADDED] = ("dir", apps)
    return build_tree(reader.kernel(), tree)


def installed(image: bytes) -> list[tuple[str, bool]]:
    """What somebody added, and whether each of them runs."""
    where = _Reader(image).tree().get(ADDED)
    if not where or where[0] != "dir":
        return []
    return sorted((name, node[2]) for name, node in where[1].items() if node[0] == "file")


def _keep_written(tree: dict) -> dict:
    """The parts of a tree that somebody put there, rather than the build.

    The build owns one directory and is about to write it again, so it goes.
    Everything else stays -- including programs, which used not to be true and
    is the entire point of being able to install one.
    """
    out = {name: node for name, node in tree.items() if name != SYSTEM}
    if SYSTEM not in tree:
        # A disk from before the system had a directory of its own, whose root
        # is full of the build's programs. They are stale by definition and
        # there is now somewhere better for them to be.
        out = {name: node for name, node in out.items() if node[0] == "dir" or not node[2]}
    return out


def reinstall(
    kernel: bytes,
    programs: list[tuple[str, bytes]],
    old: bytes,
    files: list[tuple[str, bytes]] | None = None,
) -> bytes:
    """A freshly built system on a disk somebody has been using.

    The kernel and every program come from the build, because in this project
    they are rebuilt from source on every run and a disk that keeps its own
    copy is a disk running last week's kernel -- which is exactly how `boot`
    came to be running a kernel from before a bug in it was fixed.

    Everything anybody wrote stays.
    """
    _require_unselected(old)
    return build_tree(
        kernel, _system_tree(programs, files, _keep_written(_Reader(old).tree()))
    )
