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


def test_programs_read_back():
    image = mkimage.build(_kernel(), [("ls", _kernel()), ("sh", _kernel())])
    tree = mkimage.read_tree(image)
    assert sorted(tree) == ["ls", "sh"]
    assert all(node[0] == "file" and node[2] for node in tree.values())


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
            "ls": ("file", _kernel(10), True),
            "memo": ("file", _file("mine"), False),
            "notes": ("dir", {"deep": ("file", _file("also mine"), False)}),
        },
    )
    # A newer build: a bigger `ls`, and a program that did not exist before.
    after = mkimage.reinstall(
        _kernel(60), [("ls", _kernel(20)), ("wc", _kernel(20))], first
    )
    tree = mkimage.read_tree(after)
    assert sorted(tree) == ["ls", "memo", "notes", "wc"]
    assert tree["memo"][1].startswith(_file("mine"))
    assert tree["notes"][1]["deep"][1].startswith(_file("also mine"))
    # The old `ls` is gone rather than kept beside the new one.
    assert tree["ls"][2] is True
    assert len(tree["ls"][1]) > len(mkimage.read_tree(first)["ls"][1])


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
