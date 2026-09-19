"""What a disk image must survive.

The reader and the writer are two halves of one format, so they are tested
against each other: anything written must read back, and a disk carried across
a rebuild must keep what somebody wrote and lose what the build produces.
"""

from __future__ import annotations

import pytest

import mkimage
from tas.generated import isa


def _kernel(words: int = 40) -> bytes:
    """A .texe-shaped thing, filled distinctively so two of them differ.

    mkimage never looks inside one, so what is in it does not matter --
    only that a test can tell one build from another.
    """
    header = bytes(isa.TEXE_HEADER_TRYTES * 2)
    return header + bytes([words % 128, 0]) * words


def _file(text: str) -> bytes:
    return mkimage._words([ord(c) for c in text])


@pytest.mark.parametrize("field,value", [("VERSION", isa.SUPER_VERSION - 1), ("JOURNAL", 0), ("JOURNAL", isa.SECTORS)])
def test_obsolete_or_missing_journal_is_rejected(field, value):
    image = bytearray(mkimage.build(_kernel(), []))
    offset = isa.SUPERBLOCK_SECTOR * mkimage._sector_bytes() + getattr(isa, "SUPER_OFF_" + field) * 2
    image[offset:offset + 6] = mkimage._words([value])
    with pytest.raises(mkimage.ImageError):
        mkimage.read_tree(bytes(image))


def test_journal_tail_cannot_be_allocated():
    disk = mkimage._Disk()
    disk.next_free = isa.SECTORS - isa.JOURNAL_RESERVE - 1
    disk.reserve(1)
    with pytest.raises(mkimage.ImageError, match="full"):
        disk.reserve(1)


def test_programs_read_back():
    image = mkimage.build(_kernel(), [("ls", _kernel()), ("sh", _kernel())])
    tree = mkimage.read_tree(image)
    # The build's programs live together, and the directory for added ones is
    # made even when nothing has been added: a person looking at the disk
    # should be able to see where a program would go.
    assert sorted(tree) == sorted([mkimage.SYSTEM, mkimage.ADDED])
    system = tree[mkimage.SYSTEM][1]
    assert sorted(system) == ["ls", "sh"]
    assert all(node[0] == "file" and node[2] for node in system.values())
    assert tree[mkimage.ADDED][1] == {}


def test_host_repacking_refuses_live_guest_boot_selectors():
    image = bytearray(mkimage.build(_kernel(), []))
    offset = isa.BOOT_ACTIVE * 2
    image[offset:offset + 6] = mkimage._words([isa.FIRST_DATA_SECTOR])
    for operation in (lambda: mkimage.install(bytes(image), "memo", _file("hello"), False),
                      lambda: mkimage.remove(bytes(image), "memo"),
                      lambda: mkimage.reinstall(_kernel(), [], bytes(image))):
        with pytest.raises(mkimage.ImageError, match="guest boot selections"):
            operation()


def test_a_tree_survives_a_round_trip():
    tree = {
        "memo": ("file", _file("written by hand"), False),
        "notes": (
            "dir",
            {
                "deep": ("file", _file("nested"), False),
                "deeper": ("dir", {"further": ("file", _file("three down"), False)}),
            },
        ),
    }
    back = mkimage.read_tree(mkimage.build_tree(_kernel(), tree))
    assert back["memo"][1].startswith(_file("written by hand"))
    assert back["notes"][1]["deep"][1].startswith(_file("nested"))
    assert back["notes"][1]["deeper"][1]["further"][1].startswith(_file("three down"))


def test_every_directory_knows_itself_and_its_parent():
    image = mkimage.build_tree(_kernel(), {"notes": ("dir", {})})
    reader = mkimage._Reader(image)
    names = {name: entry for name, _, entry in reader.entries(reader.root)}
    assert names["."] and names[".."]
    start = mkimage._word_at(names["."], isa.DIR_OFF_START // 3)
    up = mkimage._word_at(names[".."], isa.DIR_OFF_START // 3)
    # The root is its own parent, which is what makes walking up terminate.
    assert start == reader.root and up == reader.root

    child = mkimage._word_at(
        {n: e for n, _, e in reader.entries(reader.root)}["notes"], isa.DIR_OFF_START // 3
    )
    inside = {n: e for n, _, e in reader.entries(child)}
    assert mkimage._word_at(inside[".."], isa.DIR_OFF_START // 3) == reader.root


def test_reinstall_keeps_what_was_written_and_replaces_what_was_built():
    first = mkimage.build_tree(
        _kernel(),
        {
            mkimage.SYSTEM: ("dir", {"ls": ("file", _kernel(10), True)}),
            "mine": ("file", _kernel(10), True),
            "memo": ("file", _file("mine"), False),
            "notes": ("dir", {"deep": ("file", _file("also mine"), False)}),
        },
    )
    # A newer build: a bigger `ls`, and a program that did not exist before.
    after = mkimage.reinstall(
        _kernel(60), [("ls", _kernel(20)), ("wc", _kernel(20))], first
    )
    tree = mkimage.read_tree(after)
    assert sorted(tree) == sorted([mkimage.ADDED, mkimage.SYSTEM, "mine", "memo", "notes"])
    assert tree["memo"][1].startswith(_file("mine"))
    assert tree["notes"][1]["deep"][1].startswith(_file("also mine"))
    assert tree["mine"] == mkimage.read_tree(first)["mine"]
    assert sorted(tree[mkimage.SYSTEM][1]) == ["ls", "wc"]
    assert len(tree[mkimage.SYSTEM][1]["ls"][1]) > len(mkimage.read_tree(first)[mkimage.SYSTEM][1]["ls"][1])


def test_an_installed_program_survives_a_rebuild():
    """The whole point of the two directories.

    A rebuild replaces every program the build owns -- that is deliberate, and
    is how a fixed bug stopped coming back. Something somebody installed is not
    the build's, so a rebuild must not touch it, or installing anything would
    mean installing it again after every boot.
    """
    disk = mkimage.build(_kernel(), [("sh", _kernel(10))])
    disk = mkimage.install(disk, "mine", _kernel(30), runnable=True)
    disk = mkimage.install(disk, "notes", _file("a letter"), runnable=False)
    assert mkimage.installed(disk) == [("mine", True), ("notes", False)]

    after = mkimage.reinstall(_kernel(60), [("sh", _kernel(20))], disk)
    assert mkimage.installed(after) == [("mine", True), ("notes", False)]
    tree = mkimage.read_tree(after)
    assert tree[mkimage.ADDED][1]["notes"][1].startswith(_file("a letter"))
    # And out again, without disturbing anything else.
    gone = mkimage.remove(after, "mine")
    assert mkimage.installed(gone) == [("notes", False)]
    with pytest.raises(mkimage.ImageError):
        mkimage.remove(gone, "mine")


def test_a_disk_keeps_the_kernel_it_had_when_something_is_installed():
    """`install` is not the command that decides which kernel you are running.

    It rewrites every sector of the disk to make room, which makes losing the
    boot sectors an easy mistake and a confusing one -- the disk still mounts,
    and then does not start.
    """
    disk = mkimage.build(_kernel(123), [("sh", _kernel(10))])
    after = mkimage.install(disk, "mine", _kernel(30), runnable=True)
    edge = isa.SUPERBLOCK_SECTOR * isa.SECTOR_TRYTES * 2
    assert after[:edge] == disk[:edge]


def test_a_name_with_a_path_in_it_is_refused():
    disk = mkimage.build(_kernel(), [])
    with pytest.raises(mkimage.ImageError):
        mkimage.install(disk, "sub/thing", _kernel(), runnable=True)
    with pytest.raises(mkimage.ImageError):
        mkimage.install(disk, "", _kernel(), runnable=True)


def test_what_a_program_looks_like():
    """Whether a file may be run is asked of the file, not of its name.

    `_kernel` above is a .texe by shape and not by content, which is exactly
    the case this has to get right: a file the size of a program, that is not
    one.
    """
    real = mkimage._words([isa.TEXE_MAGIC]) + _kernel()[isa.TRYTES_PER_WORD * 2 :]
    assert mkimage.is_program(real)
    assert not mkimage.is_program(_kernel())
    assert not mkimage.is_program(_file("just words"))
    assert not mkimage.is_program(b"")


def test_the_kernel_area_comes_from_the_build():
    old = mkimage.build_tree(_kernel(10), {"memo": ("file", _file("mine"), False)})
    new = mkimage.reinstall(_kernel(200), [], old)
    edge = isa.SUPERBLOCK_SECTOR * isa.SECTOR_TRYTES * 2
    assert old[:edge] != new[:edge]
    assert mkimage.read_tree(new)["memo"][1].startswith(_file("mine"))


def test_a_foreign_disk_is_refused():
    with pytest.raises(mkimage.ImageError):
        mkimage.read_tree(b"\0" * ((isa.SUPERBLOCK_SECTOR + 1) * isa.SECTOR_TRYTES * 2))
    with pytest.raises(mkimage.ImageError):
        mkimage.read_tree(b"\0" * 16)


@pytest.mark.parametrize("name", ["A document name longer than twenty-three.txt", "x" * 215, "é" * 215])
def test_long_names_round_trip(name):
    tree = {name: ("dir", {name: ("file", _file("kept"), False)})}
    image = mkimage.build_tree(_kernel(), tree)
    assert mkimage.read_tree(image) == tree


def test_name_boundary_rejects_instead_of_truncating():
    for name in ["x" * 216, "é" * 216]:
        with pytest.raises(mkimage.ImageError, match="215"):
            mkimage.directory_entry(name, 0, 0, isa.KIND_FILE)
        with pytest.raises(mkimage.ImageError, match="215"):
            mkimage.build_tree(_kernel(), {name: ("file", _file("bad"), False)})
