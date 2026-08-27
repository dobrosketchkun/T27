"""Command line: python -m mkimage kernel.texe -o disk.timg name=prog.texe ..."""

from __future__ import annotations

import sys
from pathlib import Path

from . import ImageError, build_from_paths

USAGE = "usage: python -m mkimage <kernel.texe> -o <disk.timg> [name=file.texe ...]"


def main(argv: list[str]) -> int:
    kernel = output = None
    programs: list[tuple[str, Path]] = []
    rest = iter(argv)
    for arg in rest:
        if arg == "-o":
            output = next(rest, None)
        elif arg in ("-h", "--help"):
            print(USAGE)
            return 0
        elif "=" in arg:
            name, _, path = arg.partition("=")
            programs.append((name, Path(path)))
        else:
            kernel = arg

    if kernel is None or output is None:
        print(USAGE, file=sys.stderr)
        return 2

    try:
        image = build_from_paths(Path(kernel), programs)
    except ImageError as error:
        print(f"mkimage: {error}", file=sys.stderr)
        return 1

    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(image)
    print(f"  {out.as_posix()} — {len(image) // 2} trytes, {len(programs)} program(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
