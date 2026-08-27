"""Command line: python -m tcomp input.t27 -o output.tasm"""

from __future__ import annotations

import sys
from pathlib import Path

from .codegen import CompileError, compile_source
from .lexer import LexError
from .parser import ParseError

USAGE = "usage: python -m tcomp <input.t27> -o <output.tasm>"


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

    if source is None:
        print(USAGE, file=sys.stderr)
        return 2

    path = Path(source)
    try:
        assembly = compile_source(path.read_text(encoding="utf-8"), path.as_posix())
    except (LexError, ParseError, CompileError) as error:
        print(f"tcomp: {error}", file=sys.stderr)
        return 1

    if output is None:
        print(assembly)
    else:
        out = Path(output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(assembly, encoding="utf-8", newline="\n")
        print(f"  {out.as_posix()} — {len(assembly.splitlines())} lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
