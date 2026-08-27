"""Balanced ternary, host-side.

Deliberately a second implementation. hw/core has its own, and the two never
meet — if they disagree, a test notices. That redundancy is the point of
LAYOUT.md §2, and it is worth the duplicated forty lines.
"""

from __future__ import annotations

POW3 = [3**i for i in range(41)]


def max_magnitude(width: int) -> int:
    """Largest value representable in `width` balanced trits."""
    return (POW3[width] - 1) // 2


def wrap(value: int, width: int) -> int:
    """Wrap into the balanced range of `width` trits."""
    modulus = POW3[width]
    half = (modulus - 1) // 2
    r = value % modulus  # Python's % is floored, so r is in [0, modulus)
    return r - modulus if r > half else r


def to_trits(value: int, count: int) -> list[int]:
    """Digits, least significant first, each -1, 0 or +1."""
    v = wrap(value, count)
    out = []
    for _ in range(count):
        d = v % 3  # 0, 1 or 2
        if d == 2:
            d = -1
        out.append(d)
        v = (v - d) // 3
    return out


def from_trits(trits: list[int]) -> int:
    return sum(t * POW3[i] for i, t in enumerate(trits))


def field(word: int, lo: int, width: int, total: int = 27) -> int:
    return from_trits(to_trits(word, total)[lo : lo + width])


def with_field(word: int, lo: int, width: int, value: int, total: int = 27) -> int:
    trits = to_trits(word, total)
    trits[lo : lo + width] = to_trits(value, width)
    return from_trits(trits)


def format_trits(value: int, count: int = 27) -> str:
    """`0t` then digits, most significant first: format_trits(5) == '0t+--'."""
    trits = to_trits(value, count)
    last = max((i for i, t in enumerate(trits) if t != 0), default=0)
    return "0t" + "".join("-0+"[t + 1] for t in reversed(trits[: last + 1]))


def parse_trits(text: str) -> int | None:
    """Parse `0t+--` or a bare `+--`. None if it is not trit notation."""
    digits = text[2:] if text.startswith("0t") else text
    if not digits or any(c not in "+0-" for c in digits):
        return None
    value = 0
    for c in digits:
        value = value * 3 + {"+": 1, "0": 0, "-": -1}[c]
    return value
