"""Constants every program gets without declaring them.

Device addresses, system register numbers, cause codes and format constants,
taken from spec/ by way of the assembler's generated tables. Code written in
this language spells out an MMIO address no more than assembly does
(CLAUDE.md, zone separation).

Kept in its own module because both the parser and the code generator need it,
and the parser must not import the generator.
"""

from __future__ import annotations

try:
    from tas.generated import isa as _isa

    BUILTIN_CONSTANTS: dict[str, int] = dict(_isa.BUILTIN_SYMBOLS)

    # How far a three-way branch reaches, in words either way. Every offset in
    # the B format is the same width, so the smallest of them is the answer,
    # and it comes from spec/ rather than from anybody remembering 364.
    _widths = [f["width"] for f in _isa.FORMATS["B"] if f["kind"] == "reloff"]
    BRANCH_REACH: int = (3 ** min(_widths) - 1) // 2 if _widths else 0
except ImportError:  # pragma: no cover - only when tools/ is not on the path
    BUILTIN_CONSTANTS = {}
    BRANCH_REACH = 0
