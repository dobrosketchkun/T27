"""No commercial data needed for the optional WAD transport tests."""
from pathlib import Path
import sys

import pytest
import mkimage

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import doom


@pytest.mark.parametrize("size", [0, 1, 4, 5, 6, 49999, 50000, 50001, 50004])
def test_packed_octets(size):
    raw = (b"\xff" * 5 + bytes(range(256)) * 196)[:size]
    data = doom.pack(raw)
    assert mkimage._word_at(data, 0) == size
    assert len(data) == 6 * (1 + (size + 4) // 5)
    unpacked = b"".join(mkimage._word_at(data, i).to_bytes(5, "little")
                        for i in range(1, len(data) // 6))
    assert unpacked[:size] == raw
    assert not any(unpacked[size:])


def test_guest_must_exit_cleanly():
    assert doom.check_ok(b"WAD check passed\r\n/ $ exit\r\nbye\r\n")
    assert not doom.check_ok(b"WAD check passed\nkernel: doom died: not allowed\nbye\n")
    assert not doom.check_ok(b"WAD check passed\n")
