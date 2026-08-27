"""Command line: python -m tas input.tasm -o output.timg"""

from __future__ import annotations

import sys
from pathlib import Path

from .assembler import AsmError, assemble_file

USAGE = "usage: python -m tas <input.tasm> -o <output.timg>"


def main(argv: list[str]) -> int:
    source = output = None
    rest = iter(argv)
    for arg in rest:
        if arg == "-o":
            output = next(rest, None)
        elif arg in ("-h", "--help"):
            print(USAGE)
            return 0
        else:
            source = arg

    if source is None or output is None:
        print(USAGE, file=sys.stderr)
        return 2

    try:
        image, symbols = assemble_file(Path(source))
    except AsmError as error:
        print(f"tas: {error}", file=sys.stderr)
        return 1

    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(image)
    out.with_suffix(".tsym").write_text(symbols, encoding="utf-8", newline="\n")
    print(f"  {out.as_posix()} — {len(image) // 2} trytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
