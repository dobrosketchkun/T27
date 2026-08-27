#!/usr/bin/env python3
"""T27 task runner — the only entry point you need.

Usage:
    python do.py <command> [args]

Commands exist only once the epoch that needs them has arrived; see ROADMAP.md.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"

# CLAUDE.md: every Python process in this repository runs inside one of these.
# Matching on the directory name rather than a hardcoded absolute path keeps
# this working if Anaconda is installed somewhere else.
ALLOWED_ENVS = {
    "general_env_2": "3.14 — default",
    "general_env_1": "3.10 — only when a dependency needs it",
}


def require_conda_env() -> str:
    """Refuse to run outside an approved conda environment.

    A rule that lives only in a document gets skipped on a tired evening. This
    one fails loudly instead of quietly producing artifacts built by the wrong
    interpreter.
    """
    name = Path(sys.prefix).name
    if name in ALLOWED_ENVS:
        return name

    listing = "\n".join(f"    {env:<16} {why}" for env, why in ALLOWED_ENVS.items())
    sys.exit(
        f"\nRefusing to run: interpreter is not in an approved conda environment.\n\n"
        f"    running: {sys.executable}\n"
        f"    prefix:  {sys.prefix}\n\n"
        f"Use one of:\n{listing}\n\n"
        f"For example:\n"
        f'    & "C:\\anaconda3\\envs\\general_env_2\\python.exe" do.py {" ".join(sys.argv[1:])}\n'
        f"    conda run -n general_env_2 python do.py {' '.join(sys.argv[1:])}\n\n"
        f"See CLAUDE.md.\n"
    )


# ─── commands ──────────────────────────────────────────────────────────────


def cmd_gen(argv: list[str]) -> int:
    """Regenerate hw/ and tools/ tables from spec/."""
    sys.path.insert(0, str(ROOT / "spec"))
    import generate  # noqa: PLC0415

    return generate.main(check_only="--check" in argv)


def cmd_check(argv: list[str]) -> int:
    """Verify generated files match spec/ — what CI runs."""
    return cmd_gen(["--check"])


def cmd_test(argv: list[str]) -> int:
    """Run the test suite."""
    failures = 0

    rc = cmd_check([])
    if rc:
        failures += 1

    if shutil.which("cargo") and (ROOT / "hw" / "Cargo.toml").exists():
        rc = subprocess.call(["cargo", "test", "--manifest-path", str(ROOT / "hw" / "Cargo.toml")])
        if rc:
            failures += 1

    if (ROOT / "tools").exists() and any((ROOT / "tools").rglob("test_*.py")):
        rc = subprocess.call([sys.executable, "-m", "pytest", str(ROOT / "tools"), "-q"])
        if rc:
            failures += 1

    print("\nFAILED" if failures else "\nok")
    return 1 if failures else 0


def cmd_clean(argv: list[str]) -> int:
    """Remove build/. Generated files under hw/ and tools/ are committed and stay."""
    if BUILD.exists():
        shutil.rmtree(BUILD)
        print(f"  removed {BUILD.relative_to(ROOT).as_posix()}/")
    else:
        print("  nothing to clean")
    return 0


COMMANDS = {
    "gen": cmd_gen,
    "check": cmd_check,
    "test": cmd_test,
    "clean": cmd_clean,
}


def main() -> int:
    env = require_conda_env()

    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        print(f"Available now (running in {env}):\n")
        for name, fn in COMMANDS.items():
            print(f"    {name:<8} {(fn.__doc__ or '').splitlines()[0]}")
        print("\nMore arrive as epochs need them — see ROADMAP.md.")
        return 0

    command, rest = argv[0], argv[1:]
    if command not in COMMANDS:
        print(f"unknown command: {command}", file=sys.stderr)
        print(f"available: {', '.join(COMMANDS)}", file=sys.stderr)
        return 2

    return COMMANDS[command](rest)


if __name__ == "__main__":
    raise SystemExit(main())
