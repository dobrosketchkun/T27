"""Command line: python -m tcomp input.t27 -o output.tasm"""

from __future__ import annotations

import sys
from pathlib import Path

from .codegen import CompileError, compile_sources
from .lexer import LexError
from .parser import ParseError

USAGE = "usage: python -m tcomp [--prune] <input.t27>... -o <output.tasm>"


def main(argv: list[str]) -> int:
    paths = []
    output = None
    prune = False
    rest = iter(argv)
    for arg in rest:
        if arg == "-o":
            output = next(rest, None)
        elif arg == "--prune":
            prune = True
        elif arg in ("-h", "--help"):
            print(USAGE)
            return 0
        else:
            paths.append(Path(arg))

    if not paths:
        print(USAGE, file=sys.stderr)
        return 2

    try:
        sources = [(path.as_posix(), path.read_text(encoding="utf-8")) for path in paths]
        assembly = compile_sources(sources, prune=prune)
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
