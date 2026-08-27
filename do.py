#!/usr/bin/env python3
"""T27 task runner — the only entry point you need.

Usage:
    python do.py <command> [args]

Commands exist only once the epoch that needs them has arrived; see ROADMAP.md.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
CARGO = ROOT / "hw" / "Cargo.toml"
CLI = BUILD / "rust" / "debug" / ("t27.exe" if os.name == "nt" else "t27")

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


def load_toml(path: Path) -> dict:
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib  # type: ignore[no-redef]
    with path.open("rb") as f:
        return tomllib.load(f)


# ─── guest programs ────────────────────────────────────────────────────────


def guest_source(target: str) -> Path:
    """Resolve `sw/hello` or `sw/hello/hello.tasm` to one source file."""
    path = Path(target)
    if not path.is_absolute():
        path = ROOT / path
    if path.is_dir():
        sources = sorted(path.glob("*.tasm"))
        if not sources:
            sys.exit(f"no .tasm in {target}")
        if len(sources) > 1:
            sys.exit(f"{target} holds several .tasm files; name one")
        return sources[0]
    if not path.exists():
        sys.exit(f"no such file: {target}")
    return path


def assemble(target: str) -> Path:
    source = guest_source(target)
    sys.path.insert(0, str(ROOT / "tools"))
    from tas import AsmError, assemble_file  # noqa: PLC0415

    try:
        image, symbols = assemble_file(source)
    except AsmError as error:
        sys.exit(f"tas: {error}")

    out = BUILD / f"{source.stem}.timg"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(image)
    out.with_suffix(".tsym").write_text(symbols, encoding="utf-8", newline="\n")
    return out


def cargo(*args: str, env: dict | None = None) -> int:
    """Run cargo from hw/.

    The working directory matters: cargo reads .cargo/config.toml relative to
    where it runs, not relative to --manifest-path, and that file is what sends
    build output to build/ instead of hw/target/ (LAYOUT.md §5).
    """
    if not shutil.which("cargo"):
        sys.exit("cargo is not on PATH")
    return subprocess.call(["cargo", *args], cwd=CARGO.parent, env=env)


def cargo_build() -> None:
    if cargo("build", "--quiet"):
        sys.exit("cargo build failed")


# ─── commands ──────────────────────────────────────────────────────────────


def cmd_gen(argv: list[str]) -> int:
    """Regenerate hw/ and tools/ tables from spec/."""
    sys.path.insert(0, str(ROOT / "spec"))
    import generate  # noqa: PLC0415

    return generate.main(check_only="--check" in argv)


def cmd_check(argv: list[str]) -> int:
    """Verify generated files match spec/ — what CI runs."""
    return cmd_gen(["--check"])


def cmd_asm(argv: list[str]) -> int:
    """Assemble a guest program to build/<name>.timg."""
    if not argv:
        sys.exit("usage: do.py asm <sw/program>")
    image = assemble(argv[0])
    print(f"  {image.relative_to(ROOT).as_posix()} — {image.stat().st_size // 2} trytes")
    return 0


def cmd_run(argv: list[str]) -> int:
    """Assemble a guest program and run it headless."""
    if not argv:
        sys.exit("usage: do.py run <sw/program> [-- emulator args]")
    target, rest = argv[0], argv[1:]
    if rest and rest[0] == "--":
        rest = rest[1:]
    image = assemble(target)
    cargo_build()
    return subprocess.call([str(CLI), str(image), *rest])


def cmd_conformance(argv: list[str]) -> int:
    """Run every conformance case and compare output exactly."""
    manifest = ROOT / "tests" / "conformance" / "cases.toml"
    if not manifest.exists():
        print("  no conformance cases yet")
        return 0

    cargo_build()
    failures = 0
    executed: dict[str, int] = {}
    for case in load_toml(manifest)["case"]:
        name = case["name"]
        image = assemble(case["program"])
        result = subprocess.run(
            [str(CLI), str(image), "--coverage"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        for mnemonic, count in re.findall(r"^  ([A-Z][A-Z0-9]*) +(\d+)$", result.stderr, re.M):
            executed[mnemonic] = executed.get(mnemonic, 0) + int(count)
        problems = []
        if "stdout" in case and result.stdout != case["stdout"]:
            problems.append(f"stdout {result.stdout!r}, expected {case['stdout']!r}")
        if "exit" in case and result.returncode != case["exit"]:
            problems.append(f"exit {result.returncode}, expected {case['exit']}")
        if problems:
            failures += 1
            print(f"  FAIL {name}")
            for problem in problems:
                print(f"       {problem}")
            if result.stderr.strip():
                print(f"       stderr: {result.stderr.strip()}")
        else:
            print(f"  ok   {name}")

    # ROADMAP.md, E1: every opcode exercised by the conformance suite. A claim
    # like that is worth measuring — an instruction nothing runs is an
    # instruction nobody has checked.
    if executed:
        missed = sorted(m for m, count in executed.items() if count == 0)
        if missed:
            failures += 1
            print(f"\n  FAIL coverage — never executed: {' '.join(missed)}")
        else:
            print(f"\n  ok   coverage — all {len(executed)} instructions executed")

    return 1 if failures else 0


def cmd_test(argv: list[str]) -> int:
    """Spec check, Rust and Python unit tests, then conformance."""
    stages = []

    print("spec")
    stages.append(("spec", cmd_check([])))

    if shutil.which("cargo"):
        print("\nrust")
        stages.append(("rust", cargo("test", "--quiet")))

    print("\npython")
    stages.append(
        (
            "python",
            subprocess.call(
                [sys.executable, "-m", "pytest", "-q", "--no-header", "tas"],
                cwd=ROOT / "tools",
            ),
        )
    )

    print("\nconformance")
    stages.append(("conformance", cmd_conformance([])))

    failed = [name for name, rc in stages if rc]
    print("\nFAILED: " + ", ".join(failed) if failed else "\nok")
    return 1 if failed else 0


def cmd_fuzz(argv: list[str]) -> int:
    """Soak the differential fuzzer: do.py fuzz [rounds] [seed]."""
    env = dict(os.environ)
    if argv:
        env["T27_FUZZ_ROUNDS"] = argv[0]
    if len(argv) > 1:
        env["T27_FUZZ_SEED"] = argv[1]
    return cargo(
        "test", "--release", "differential_soak",
        "--", "--ignored", "--nocapture",
        env=env,
    )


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
    "asm": cmd_asm,
    "run": cmd_run,
    "conformance": cmd_conformance,
    "test": cmd_test,
    "fuzz": cmd_fuzz,
    "clean": cmd_clean,
}


def main() -> int:
    env = require_conda_env()

    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        print(f"Available now (running in {env}):\n")
        for name, fn in COMMANDS.items():
            print(f"    {name:<12} {(fn.__doc__ or '').splitlines()[0]}")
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
