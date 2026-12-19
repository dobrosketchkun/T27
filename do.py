#!/usr/bin/env python3
"""T27 task runner — the only entry point you need.

Usage:
    python do.py <command> [args]

Commands exist only once the epoch that needs them has arrived; see
docs/ROADMAP.md.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import re
import shutil
import subprocess
import time
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
CARGO = ROOT / "hw" / "Cargo.toml"
EXE = "t27.exe" if os.name == "nt" else "t27"
CLI = BUILD / "rust" / "debug" / EXE
FAST_CLI = BUILD / "rust" / "release" / EXE
GUI_EXE = "t27-gui.exe" if os.name == "nt" else "t27-gui"
COPY_EXE = "t27-copy.exe" if os.name == "nt" else "t27-copy"
TRANSFER_EXE = "t27-transfer.exe" if os.name == "nt" else "t27-transfer"
FAST_TRANSFER = BUILD / "rust" / "release" / TRANSFER_EXE
FAST_COPY = BUILD / "rust" / "release" / COPY_EXE
FAST_GUI = BUILD / "rust" / "release" / GUI_EXE
GUI = BUILD / "rust" / "debug" / ("t27-gui.exe" if os.name == "nt" else "t27-gui")
RUST_BUILD = BUILD / "rust"
# Independent test jobs may share Cargo's locked output while keeping generated
# assembly, ROMs and mutable guest disks separate. Child Python jobs inherit it.
build_tag = os.environ.get("T27_BUILD_TAG", "")
if build_tag:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", build_tag):
        sys.exit("T27_BUILD_TAG must be a single alphanumeric, underscore or hyphen name")
    BUILD = BUILD / build_tag
LIB = ROOT / "sw" / "lib"
ULIB = ROOT / "sw" / "ulib"
BOOT = ROOT / "sw" / "boot"
KERNEL = ROOT / "sw" / "kernel"
USER = ROOT / "sw" / "user"
APP = ROOT / "sw" / "app"
WLIB = ROOT / "sw" / "wlib"

# CLAUDE.md: every Python process in this repository runs inside one of these.
# Matching on the directory name rather than a hardcoded absolute path keeps
# this working if Anaconda is installed somewhere else.
ALLOWED_ENVS = {
    "general_env_2": "3.14 — default",
    "general_env_1": "3.10 — only when a dependency needs it",
}


def require_conda_env() -> str:
    """Refuse to run under a conda environment this repository has not approved.

    A rule that lives only in a document gets skipped on a tired evening. This
    one fails loudly instead of quietly producing artifacts built by the wrong
    interpreter.

    It is a rule about *this* checkout, where every interpreter belongs to one
    conda install and picking the wrong one is a real mistake. On a computer
    with no conda on it there is nothing to get wrong, so any Python new enough
    to run the tools will do -- otherwise nobody who cloned this could run a
    single command.
    """
    name = Path(sys.prefix).name
    if name in ALLOWED_ENVS:
        return name

    conda = (Path(sys.prefix) / "conda-meta").is_dir() or bool(os.environ.get("CONDA_PREFIX"))
    if not conda:
        if sys.version_info < (3, 10):
            sys.exit(
                f"\nRefusing to run: this needs Python 3.10 or newer, "
                f"and {sys.version.split()[0]} is older than that.\n"
            )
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


# What a person unpacking the archive runs. Both scripts do the same three
# things: stand in their own directory, make a disk of their own the first time,
# and start the machine with a clock that is not 1970.
RUN_BAT = """@echo off
cd /d "%~dp0"
if not exist disk.timg copy system.timg disk.timg >nul
{gui} --rom rom.bin --disk disk.timg --disk-out disk.timg --time now %*
"""

RUN_SH = """#!/bin/sh
cd "$(dirname "$0")"
[ -f disk.timg ] || cp system.timg disk.timg
exec ./{gui} --rom rom.bin --disk disk.timg --disk-out disk.timg --time now "$@"
"""

README = """T27 {version}
{rule}

A balanced-ternary computer: the machine, an operating system, and the
programs that run on it. Everything here runs on the emulator; nothing in it
needs an interpreter, a runtime or anything else installed.

Built for the machine it was packaged on -- the binaries are native, so this
archive is for one kind of computer and not for all of them.

Running it
----------

    run.bat                 Windows
    ./run.sh                everything else

That opens a window with a desktop in it. The first run copies system.timg to
disk.timg and uses that from then on, so what you write is still there next
time. Delete disk.timg to start again from a clean system.

Without a window, on this terminal. The run scripts make disk.timg the first
time; doing it by hand, make it yourself first, or the emulator will tell you
there is no such file:

    copy system.timg disk.timg          (Windows; elsewhere: cp)
    {cli} --rom rom.bin --disk disk.timg --disk-out disk.timg --time now

Type `help` at the prompt. `ls /system` is what came with the machine and
`ls /apps` is anything added to it.

What is here
------------

    {gui}          the machine, with a screen, a keyboard and a mouse
    {cli}              the machine, on this terminal
    {copy}         command-line file and folder transfers
    t27-transfer.exe  Windows File Transfer desktop app
    rom.bin              the boot ROM, loaded at address 0
    system.timg          the disk: kernel, programs, font, a test picture
    disk.timg            yours, made on the first run

Moving a file in or out
-----------------------

Open File Transfer in the guest launcher, then double-click t27-transfer.exe
on Windows. Add files/folders using native Windows pickers, then Send package.
Use the Receive tab to download guest items to a Windows folder.
Interactive graphical sessions configure the local link automatically.

Existing destinations are kept. Raw mode preserves host octets; native text
converts UTF-8; native words preserves arbitrary T27 data, including archives.
Close the guest File Transfer window to stop access.

For command-line transfers, start a segment and run `share` in the guest:

    {gui} --rom rom.bin --disk disk.timg --disk-out disk.timg --time now ^
        --net 9001 --net-peer 9002

Then, in another terminal here:

    {copy} --who                          which machines answer
    {copy} --list t27:/system             what is on it
    {copy} notes.txt t27:/notes.txt       onto the machine
    {copy} t27:/system/testcard.png testcard.png     off it

`t27:` marks the side that is on the machine. It works the other way round too
-- `--peer host:port` reaches a machine on a different computer.

Two machines
------------

The link is a real one -- the frames are carried by the host, and everything
above a frame is done by the guest. Two machines on one segment:

    copy system.timg one.timg
    copy system.timg two.timg
    {cli} --rom rom.bin --disk one.timg --net 9001 --net-peer 9002
    {cli} --rom rom.bin --disk two.timg --net 9002 --net-peer 9001

A disk each. Two machines sharing one file would be two machines with the same
files, which is not what a network is for.

Then `net` says where each of them is, `net listen <port>` waits, and
`net send <address> <port> ...` sends. `chat` is the same thing in a window,
and `share` offers one machine's files to the other.
A peer may be `host:port`, so the two machines need not be on one computer.

Things worth knowing
--------------------

The clock is UTC. The machine has no idea what a time zone is yet, so the
panel's clock is hours out unless you happen to live on the meridian.

`--help` on any of the three binaries lists everything else they take.

"""


def load_toml(path: Path) -> dict:
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib  # type: ignore[no-redef]
    with path.open("rb") as f:
        return tomllib.load(f)


# ─── guest programs ────────────────────────────────────────────────────────


def tas_module():
    sys.path.insert(0, str(ROOT / "tools"))
    import tas  # noqa: PLC0415

    return tas


def tcomp_module():
    sys.path.insert(0, str(ROOT / "tools"))
    import tcomp  # noqa: PLC0415

    return tcomp


def closed_program(sources: list[Path]) -> bool:
    """Only the installed user programs with known non-calling assembly."""
    safe = {ULIB / "urt.tasm", USER / "comp/spec.tasm", USER / "asm/isa.tasm",
            USER / "debug/break.tasm", APP / "view/match.tasm"}
    return (bool(sources) and sources[0].parent.parent in (USER, APP)
            and all(p.suffix == ".t27" or p in safe for p in sources))


def compiler_command(sources: list[Path]) -> str:
    return "comp --prune " if closed_program(sources) else "comp "


def compile_language(sources: list[Path], output: Path | None = None) -> list[Path]:
    """Turn every .t27 into .tasm, leaving .tasm sources alone.

    The compiler emits assembly rather than an image, so when codegen is wrong
    the evidence is readable, and the .line directives it plants keep the
    debugger pointed at the .t27 file.
    """
    language = [path for path in sources if path.suffix == ".t27"]
    if not language:
        return sources
    tcomp = tcomp_module()
    BUILD.mkdir(parents=True, exist_ok=True)
    try:
        # All of them at once, so names are visible across files without
        # forward declarations — the same unit rule tas uses for assembly.
        assembly = tcomp.compile_sources(
            [(path.as_posix(), path.read_text(encoding="utf-8")) for path in language],
            prune=closed_program(sources),
        )
    except (tcomp.LexError, tcomp.ParseError, tcomp.CompileError) as error:
        sys.exit(f"tcomp: {error}")
    output = output or BUILD
    output.mkdir(parents=True, exist_ok=True)
    generated = output / f"{language[0].stem}.gen.tasm"
    generated.write_text(assembly, encoding="utf-8", newline="\n")
    return [generated] + [path for path in sources if path.suffix != ".t27"]


def program_sources(target: str) -> tuple[str, list[Path]]:
    """A program's own sources, plus the shared runtime.

    Every program except the ROM and the runtime itself is assembled together
    with sw/lib. There is no linker (spec/formats.toml says why), so this
    convention is what lets a shared library exist at all.
    """
    path = Path(target)
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        sys.exit(f"no such program: {target}")

    if path.is_dir():
        # Compiled sources first, so `_start` lands at the program base.
        directory = path
        sources = sorted(path.glob("*.t27")) + sorted(path.glob("*.tasm"))
    else:
        directory, sources = path.parent, [path]
    if not sources:
        sys.exit(f"nothing to build in {target}")

    # Which runtime a program gets. Anything under sw/user or sw/app runs in
    # user mode and reaches the console through system calls; everything else
    # runs in kernel mode and writes to the device directly. One runtime cannot
    # do both, which is the separation working rather than an inconvenience.
    #
    # sw/app is sw/user plus the widget library. The split is only about what
    # gets linked: `ls` has no use for a button and should not carry the code
    # for one, and every program image is a file on a disk that is not large.
    libraries: list[Path] = []
    # Optional guest programs use the same runtime but stay off the
    # base image and out of the guest system reproduction manifest.
    if directory.parent in (USER, ROOT / "sw" / "optional"):
        libraries = [ULIB]
    elif directory.parent == APP:
        libraries = [WLIB, ULIB]
    elif directory not in (LIB, ULIB, WLIB, BOOT):
        libraries = [LIB]
    # Where a program lives decides what it gets, and that cannot say "an app
    # that also wants the network stack". A program that needs a library the
    # convention does not hand it says so in a file called `uses`, one name a
    # line -- because nobody wants a thousand lines of cryptography compiled
    # into `ls`, and every program image is a file on a disk that is not large.
    # Libraries may say `uses` too -- the network stack is built on the
    # cryptography -- so this walks the list as it grows.
    wanted = [directory] + libraries
    at = 0
    while at < len(wanted):
        manifest = wanted[at] / "uses"
        at += 1
        if not manifest.exists():
            continue
        for line in manifest.read_text(encoding="utf-8").splitlines():
            name = line.split("#")[0].strip()
            if not name:
                continue
            extra = ROOT / "sw" / name
            if not extra.is_dir():
                sys.exit(f"{directory.name}/uses: there is no library sw/{name}")
            if extra not in libraries:
                libraries.append(extra)
                wanted.append(extra)

    for library in libraries:
        if library.is_dir():
            sources += sorted(library.glob("*.t27")) + sorted(library.glob("*.tasm"))
    return directory.name, sources


def build_rom() -> Path:
    """Assemble the boot ROM: flat, not a .texe, because nothing exists to
    parse a header at the moment the ROM runs."""
    tas = tas_module()
    isa = tas.generated.isa
    try:
        _, memory = tas.assemble_files(sorted(BOOT.glob("*.tasm")), origin=isa.ROM_BASE)
    except tas.AsmError as error:
        sys.exit(f"tas: {error}")
    BUILD.mkdir(parents=True, exist_ok=True)
    rom = BUILD / "rom.bin"
    image = tas.to_image(memory)
    if len(image) > isa.BOOT_INFO * 2:
        sys.exit("boot ROM overlaps the boot-information handoff area")
    rom.write_bytes(image)
    return rom


def build_texe(target: str, *, timings=None) -> tuple[str, bytes, object]:
    """Compile, assemble and package one program. Returns its name, its
    executable, and the assembler, whose labels a symbol file needs."""
    tas = tas_module()
    isa = tas.generated.isa
    name, sources = program_sources(target)
    started = time.perf_counter()
    sources = compile_language(sources, BUILD / "asm" / name)
    assembled_from = time.perf_counter()
    try:
        assembler, memory = tas.assemble_files(sources, origin=isa.PROGRAM_BASE)
        texe = tas.to_texe(memory, assembler.entry())
    except (tas.AsmError, tas.ImageError) as error:
        sys.exit(f"tas ({target}): {error}")
    if timings is not None:
        timings.update(language_s=assembled_from - started,
                       assembly_s=time.perf_counter() - assembled_from)
    BUILD.mkdir(parents=True, exist_ok=True)
    (BUILD / f"{name}.texe").write_bytes(texe)
    return name, texe, assembler


def program_dirs() -> list[Path]:
    if not USER.is_dir():
        return []
    directories = list(USER.iterdir())
    if APP.is_dir():
        directories += list(APP.iterdir())
    return [d for d in sorted(directories, key=lambda p: p.name)
            if d.is_dir() and any(d.glob("*.t27"))]


def user_programs() -> list[tuple[str, bytes]]:
    return [build_texe(str(directory))[:2] for directory in program_dirs()]


def system_files() -> list[tuple[str, bytes]]:
    """What the build produces that is not a program.

    The font and the pictures. They go on the disk as ordinary files rather
    than into the kernel, because they are data and the whole point of E7 was
    that data lives in files.
    """
    out = []
    # Source shipped with the guest SDK, consumed by the guest compiler.
    sys.path.insert(0, str(ROOT / "tools"))
    import mkimage
    for source in sorted(ULIB.glob("urt.*")) + [ROOT / "sw/flib/files.t27", ROOT / "sw/ilib/document.t27", ROOT / "sw/slib/session.t27", ROOT / "sw/plib/pixels.t27", ROOT / "sw/tlib/utf8.t27"]:
        out.append((source.name, mkimage._words(
            [ord(c) for c in source.read_text(encoding="utf-8")])))
    # Pictures, as they are. Nothing converts them: the machine reads the PNG
    # that any other computer would read, which is the whole reason there is a
    # decoder in sw/app/view.
    pictures = ROOT / "sw" / "pictures"
    if pictures.is_dir():
        sys.path.insert(0, str(ROOT / "tools"))
        import mkimage  # noqa: PLC0415

        for source in sorted(pictures.iterdir()):
            if source.suffix in (".png", ".jpg"):
                out.append((source.name, mkimage.from_host_bytes(source.read_bytes())))
    # Plain text the system reads: which program opens which file, so far.
    # Text, so it is one word a character rather than a word a byte -- it is
    # read by a program on the machine, not carried back to a host.
    system = ROOT / "sw" / "system"
    if system.is_dir():
        for source in sorted(system.iterdir()):
            if source.is_file():
                out.append((source.name, mkimage._words(
                    [ord(c) for c in source.read_text(encoding="utf-8")])))

    fonts = ROOT / "sw" / "font"
    if fonts.is_dir():
        sys.path.insert(0, str(ROOT / "tools"))
        import tfont  # noqa: PLC0415

        for source in sorted(fonts.glob("*.tfont")):
            out.append((source.stem, tfont.compile_path(source)))
        for source in sorted(fonts.glob("*.ufont")):
            out.append((source.stem + ".font", source.read_bytes()))
    return out


def assemble(target: str) -> tuple[Path, Path]:
    """Build a bootable disk image and its symbol file.

    Building sw/kernel builds an operating system: the kernel plus every
    program under sw/user, laid out by mkimage. Anything else is a standalone
    program, which is still how most of sw/ is tested.
    """
    tas = tas_module()
    name, texe, assembler = build_texe(target)

    BUILD.mkdir(parents=True, exist_ok=True)
    image = BUILD / f"{name}.timg"
    if Path(target).resolve() == KERNEL:
        sys.path.insert(0, str(ROOT / "tools"))
        import mkimage  # noqa: PLC0415

        try:
            image.write_bytes(mkimage.build(texe, user_programs(), system_files()))
        except mkimage.ImageError as error:
            sys.exit(f"mkimage: {error}")
    else:
        image.write_bytes(tas.to_timg(texe))

    return image, write_symbols(name, assembler)


def write_symbols(name, assembler) -> Path:
    tas = tas_module()
    isa = tas.generated.isa
    # The ROM's labels and lines go in too, so the boot path is debuggable
    # like anything else.
    labels = dict(assembler.labels)
    line_table = tas.format_lines(assembler)
    try:
        rom_assembler, _ = tas.assemble_files(sorted(BOOT.glob("*.tasm")), origin=isa.ROM_BASE)
        labels.update({f"rom.{k}": v for k, v in rom_assembler.labels.items()})
        line_table += tas.format_lines(rom_assembler)
    except tas.AsmError:
        pass

    symbols = BUILD / f"{name}.tsym"
    symbols.write_text(tas.format_symbols(labels), encoding="utf-8", newline="\n")
    (BUILD / f"{name}.tline").write_text(line_table, encoding="utf-8", newline="\n")
    return symbols


def emulator_args(target: str) -> list[str]:
    rom = build_rom()
    image, symbols = assemble(target)
    args = ["--rom", str(rom), "--disk", str(image), "--symbols", str(symbols)]
    lines = symbols.with_suffix(".tline")
    if lines.exists():
        args += ["--lines", str(lines)]
    return args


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


def cargo_build_fast() -> None:
    """The optimised emulator, for the cases that drive the whole system.

    A system case is tens of millions of instructions -- booting is half a
    million and every command is another half -- and the debug build runs them
    at a speed that turns the suite into a coffee break.
    """
    if cargo("build", "--quiet", "--release"):
        sys.exit("cargo build --release failed")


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
    """Build a guest program, or the whole system from sw/kernel."""
    if not argv:
        sys.exit("usage: do.py asm <sw/program>")
    rom = build_rom()
    image, _ = assemble(argv[0])
    for path in (rom, image):
        print(f"  {path.relative_to(ROOT).as_posix()} — {path.stat().st_size // 2} trytes")
    return 0


def cmd_run(argv: list[str]) -> int:
    """Boot a guest program from a disk image."""
    if not argv:
        sys.exit("usage: do.py run <sw/program> [-- emulator args]")
    target, rest = argv[0], argv[1:]
    if rest and rest[0] == "--":
        rest = rest[1:]
    args = emulator_args(target)
    cargo_build()
    return subprocess.call([str(CLI), *args, *rest])


def _digest(parts) -> str:
    h = hashlib.sha256()
    for part in parts:
        h.update(len(part).to_bytes(8, "little"))
        h.update(part)
    return h.hexdigest()


def _boot_compile(directory: Path) -> tuple[str, float, dict]:
    start = time.perf_counter()
    timings = {}
    name, _, assembler = build_texe(str(directory), timings=timings)
    if directory == KERNEL:
        write_symbols(name, assembler)
    return name, time.perf_counter() - start, timings


def _replace(path: Path, data: bytes) -> None:
    # Interrupted installation must leave the previous disk usable.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as staging:
        tmp = Path(staging.name)
        try:
            staging.write(data)
            staging.close()
            # On Windows a reader without delete sharing can briefly
            # block an atomic replacement. Never remove the old disk.
            for attempt in range(6):
                try:
                    tmp.replace(path)
                    break
                except PermissionError as exc:
                    if getattr(exc, "winerror", None) not in (5, 32) or attempt == 5:
                        raise
                    time.sleep(0.01 * 2**attempt)
        finally:
            tmp.unlink(missing_ok=True)


def prepare_boot(fresh: bool, stats: dict) -> list[str]:
    """Build only stale programs. Keep the uncached assembler for verification."""
    start = time.perf_counter()
    rom = build_rom()
    import mkimage

    disk = BUILD / "disk.timg"
    manifest = BUILD / "boot.json"
    try:
        previous = json.loads(manifest.read_bytes())
        if not isinstance(previous, dict):
            previous = {}
    except (OSError, ValueError):
        previous = {}

    from concurrent.futures import ThreadPoolExecutor
    try:
        workers = int(os.environ.get("T27_JOBS", min(4, os.cpu_count() or 1)))
    except ValueError:
        sys.exit("T27_JOBS must be a positive integer")
    if workers < 1:
        sys.exit("T27_JOBS must be a positive integer")
    tools = ROOT / "tools"
    toolchain = [Path(__file__).resolve(), *sorted((tools / "tas").rglob("*.py")),
                 *sorted((tools / "tcomp").rglob("*.py"))]
    directories = {}
    inputs = {}
    outputs = {}
    for directory in [KERNEL, *program_dirs()]:
        name, sources = program_sources(str(directory))
        if name in directories:
            sys.exit(f"duplicate boot target: {name}")
        directories[name] = directory
        inputs[name] = sources
        outputs[name] = [BUILD / f"{name}.texe"]
        if directory == KERNEL:
            sources += sorted(BOOT.glob("*.tasm"))
            outputs[name].extend([BUILD / "kernel.tsym", BUILD / "kernel.tline"])

    # Read each shared input once. Preserve source order within each target
    # and include paths because they appear in debugger line tables.
    def fingerprint(path):
        return path, _digest([path.as_posix().encode(), path.read_bytes()]).encode()

    def read_output(name):
        data = [p.read_bytes() for p in outputs[name]]
        return data[0], [keys[name], _digest(data)]

    def validate(name):
        record = previous.get(name)
        if not isinstance(record, list) or len(record) != 2 or record[0] != keys[name]:
            return None
        try:
            result = read_output(name)
        except OSError:
            return None
        return result if result[1] == record else None

    with ThreadPoolExecutor(max_workers=min(workers, 8)) as readers:
        unique = dict.fromkeys(toolchain)
        for sources in inputs.values():
            unique.update(dict.fromkeys(sources))
        hashes = dict(readers.map(fingerprint, unique))
        common = _digest(hashes[p] for p in toolchain).encode()
        keys = {name: _digest([common, *(hashes[p] for p in sources)])
                for name, sources in inputs.items()}
        cached = dict(zip(outputs, readers.map(validate, outputs)))
    pending = [directories[name] for name in outputs if cached[name] is None]
    stats["discovery_s"] = time.perf_counter() - start
    start = time.perf_counter()
    jobs = min(len(pending), workers, 61 if os.name == "nt" else workers)
    if jobs > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            built = list(pool.map(_boot_compile, pending))
    else:
        built = list(map(_boot_compile, pending))
    stats["compiled"] = {name: elapsed for name, elapsed, _ in built}
    stats["phases"] = {name: timings for name, _, timings in built}
    stats["compile_s"] = time.perf_counter() - start
    start = time.perf_counter()
    current = {}
    programs = []
    for name in outputs:
        executable, current[name] = cached[name] or read_output(name)
        programs.append((name, executable))
    _, kernel = programs.pop(0)
    files = system_files()
    old = None if fresh or not disk.exists() else disk.read_bytes()
    stats["assets_s"] = time.perf_counter() - start
    start = time.perf_counter()
    try:
        if old is None:
            image = mkimage.build(kernel, programs, files)
            stats["install"] = "fresh"
        else:
            image = mkimage.reinstall(kernel, programs, old, files)
            stats["install"] = "unchanged" if image == old else "reinstall"
    except mkimage.ImageError as error:
        sys.exit(f"do.py: {disk.name} cannot be prepared ({error})")
    if image != old:
        _replace(disk, image)
    if current != previous:
        _replace(manifest, json.dumps(current, sort_keys=True).encode())
    stats["install_s"] = time.perf_counter() - start
    return ["--rom", str(rom), "--disk", str(disk), "--symbols", str(BUILD / "kernel.tsym"),
            "--lines", str(BUILD / "kernel.tline")]


def cmd_boot(argv: list[str]) -> int:
    """Turn the machine on, with a disk that keeps your files.

    `--screen` opens a window and runs the same system in it. Nothing about the
    image changes: the kernel asks whether anything is showing the screen and
    comes up on it if so, on this terminal if not.

    `run` starts a freshly built image every time, which is what a test wants.
    This keeps one disk in the drive and writes it back when the machine stops,
    so a file written in one session is there in the next.

    Unchanged programs reuse validated outputs. A changed system is reinstalled
    while preserving user files. --fresh resets the disk.
    """
    started = time.perf_counter()
    stats = {}
    fresh = "--fresh" in argv
    screen = "--screen" in argv
    rest = [a for a in argv if a not in ("--fresh", "--screen")]
    if rest and rest[0] == "--":
        rest = rest[1:]

    # Cargo writes build/rust independently of the guest image. Still let
    # Cargo validate its inputs on every launch, including toolchain changes.
    from concurrent.futures import ThreadPoolExecutor

    def build_frontend():
        start = time.perf_counter()
        # Match the workspace build used by the other commands. Selecting
        # a single package can change Cargo's unified dependency features.
        cargo_build_fast()
        return time.perf_counter() - start

    with ThreadPoolExecutor(max_workers=1) as pool:
        frontend = pool.submit(build_frontend)
        args = prepare_boot(fresh, stats)
        stats["prepare_s"] = time.perf_counter() - started
        stats["cargo_s"] = frontend.result()
    disk = BUILD / "disk.timg"
    stats["launch_s"] = time.perf_counter() - started
    if os.environ.get("T27_TIMINGS"):
        print(json.dumps(stats), file=sys.stderr, flush=True)
    # A person's session starts now, so the dates on the files they write mean
    # something; a test run starts at the epoch and stays reproducible.
    now = str(int(time.time()))
    if screen:
        # The same disk, the same kernel, a window instead of this terminal.
        # The kernel decides which by asking whether anything is showing the
        # screen, so nothing about the image changes.
        # The window has no debugger to give symbols to.
        windowed = []
        skip = False
        for arg in args:
            if skip:
                skip = False
                continue
            if arg in ("--symbols", "--lines"):
                skip = True
                continue
            windowed.append(arg)
        # The clock, which the window front end used not to be given at all --
        # so the desktop's panel showed 00:00 and every file anybody wrote was
        # dated 1970.
        return subprocess.call(
            [str(FAST_GUI), *windowed, "--disk-out", str(disk), "--time", "now", *rest]
        )
    # No step limit: a budget is a way of noticing a test has wedged, and
    # somebody sitting at a prompt has not wedged.
    return subprocess.call(
        [str(FAST_CLI), *args, "--disk-out", str(disk), "--time", now, "--max-steps", "0", *rest]
    )


def cmd_shots(argv: list[str]) -> int:
    """Take the screenshots in README.md again.

        do.py shots [name...]

    Every picture in the README is this system running, driven by the same
    kind of mouse and key script the screen tests use. A screenshot nobody can
    take again is a photograph of whatever the program looked like the day
    somebody cropped it.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import screenshots  # noqa: PLC0415

    cargo_build_fast()
    rom = build_rom()
    image, _ = assemble("sw/kernel")
    return screenshots.take_all(FAST_GUI, rom, image, argv)


def cmd_gui(argv: list[str]) -> int:
    """Boot a guest program in a window."""
    if not argv:
        sys.exit("usage: do.py gui <sw/program> [-- emulator args]")
    target, rest = argv[0], argv[1:]
    if rest and rest[0] == "--":
        rest = rest[1:]
    rom = build_rom()
    image, _ = assemble(target)
    cargo_build()
    return subprocess.call([str(GUI), "--rom", str(rom), "--disk", str(image), *rest])


def cmd_wasm(argv: list[str]) -> int:
    """Build for WebAssembly, check it under node, and lay out a page."""
    target = argv[0] if argv else "sw/paint"
    if cargo("build", "-p", "t27-wasm", "--target", "wasm32-unknown-unknown", "--release"):
        sys.exit("the wasm build failed — is the target installed?")

    module = RUST_BUILD / "wasm32-unknown-unknown" / "release" / "t27_wasm.wasm"
    rom = build_rom()
    image, _ = assemble(target)

    web = BUILD / "web"
    web.mkdir(parents=True, exist_ok=True)
    source = ROOT / "hw" / "frontend-wasm" / "web"
    for name in ("index.html", "t27.js"):
        shutil.copy(source / name, web / name)
    shutil.copy(module, web / "t27_wasm.wasm")
    shutil.copy(rom, web / "rom.bin")
    shutil.copy(image, web / "disk.timg")
    print(f"  {web.relative_to(ROOT).as_posix()}/ — serve it and open index.html")

    if not shutil.which("node"):
        print("  FAIL node is not on PATH; WASM execution was not verified")
        return 1

    # Compiling for wasm32 is not evidence that it works. Run it.
    return subprocess.call(
        [
            "node",
            str(ROOT / "tests" / "wasm" / "run.mjs"),
            str(module),
            str(rom),
            str(image),
        ],
        stdin=subprocess.DEVNULL,
    )


def output_matches(said: str, wanted: str) -> bool:
    """Exactly, except where the case wrote `...`.

    One case pins the address of a faulting instruction, which is a real thing
    to check -- the kernel says *where* a program died -- and a number that
    moves whenever the compiler emits a different amount of code before that
    line. Three compiler changes in one afternoon each broke a passing test
    that was not testing the compiler. `...` matches a run of anything but a
    newline, so the case can say "an address here" and still say everything
    else exactly.
    """
    if "..." not in wanted:
        return said == wanted
    anything = "[^" + chr(92) + "n]*"
    pattern = "".join(
        anything if piece == "..." else re.escape(piece)
        for piece in re.split(r"(\.\.\.)", wanted)
    )
    return re.fullmatch(pattern, said) is not None


def cmd_conformance(argv: list[str]) -> int:
    """Run every conformance case and compare output exactly."""
    manifest = ROOT / "tests" / "conformance" / "cases.toml"
    if not manifest.exists():
        print("  no conformance cases yet")
        return 0

    cargo_build()
    cargo_build_fast()
    failures = 0
    executed: dict[str, int] = {}
    images: dict[str, list[str]] = {}
    for case in load_toml(manifest)["case"]:
        name = case["name"]
        target = case["program"]
        if target not in images:
            images[target] = emulator_args(target)
        args = list(images[target])
        # A case that drives the whole system does tens of millions of
        # instructions -- booting alone is about a million -- so it says how
        # long it needs rather than sharing one budget with `hello`.
        emulator = CLI
        if "steps" in case:
            args += ["--max-steps", str(case["steps"])]
            emulator = FAST_CLI
        result = subprocess.run(
            [str(emulator), *args, "--coverage"],
            capture_output=True,
            # Bytes, not text: Python's text mode would turn every newline in
            # the input into a carriage return and a newline on Windows, and
            # the guest would see a blank line after every command -- which it
            # would be right to.
            #
            # A case that drives the system types at it. The emulator takes all
            # of stdin at startup and then reports end of input, so the run is
            # as reproducible as one with no input at all.
            input=case.get("stdin", "").encode("utf-8"),
            timeout=60,
        )
        stdout = result.stdout.decode("utf-8", "replace")
        stderr = result.stderr.decode("utf-8", "replace")
        for mnemonic, count in re.findall(r"^  ([A-Z][A-Z0-9]*) +(\d+)$", stderr, re.M):
            executed[mnemonic] = executed.get(mnemonic, 0) + int(count)
        problems = []
        if "stdout" in case and not output_matches(stdout, case["stdout"]):
            problems.append(f"stdout {stdout!r}, expected {case['stdout']!r}")
        if "exit" in case and result.returncode != case["exit"]:
            problems.append(f"exit {result.returncode}, expected {case['exit']}")
        if problems:
            failures += 1
            print(f"  FAIL {name}")
            for problem in problems:
                print(f"       {problem}")
            if stderr.strip():
                print(f"       stderr: {stderr.strip()}")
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


# Where a window lands, which is the one thing every screen case needs to know
# and the one thing no program is allowed to ask. It is written here rather
# than as pixel coordinates in each case, because the layout moved twice in E10
# -- once when the panel started keeping the top of the screen -- and each move
# meant rewriting a number in twenty places, most of them wrong the first time.
#
# Window 0 is the console the kernel opens for itself, which the panel pushes
# down when it docks. After that they cascade, and the count includes the panel.
def read_ppm(path: Path) -> tuple[int, int, bytes]:
    """A screenshot, as width, height and three bytes a pixel."""
    raw = path.read_bytes()
    if not raw.startswith(b"P6"):
        raise ValueError(f"{path} is not a binary PPM")
    parts = raw.split(b"\n", 3)
    width, height = (int(n) for n in parts[1].split())
    return width, height, parts[3]


def window_origin(index: int) -> tuple[int, int]:
    # The dock is window zero in a graphical session. Rescue has no dock.
    return (24, 60) if index == 0 else (24 + index * 28, 108 + index * 24)


def desktop_keys(script: str) -> str:
    """Open the real Terminal through the guest Ctrl+Alt+T shortcut first."""
    return "\0" * 80 + "\x1b[116;7u" + "\0" * 59 + script


def desktop_mouse(script: str = "") -> str:
    return ";".join(["1100,650,-"] * 140) + (";" + script if script else "")


def cmd_screen(argv: list[str]) -> int:
    """Run every graphical case and compare what is on the screen.

    The text is read back off the screenshot by matching each cell against the
    glyph that would have drawn it, so a case says what the machine *said* and
    not what its pixels happened to be. Checking a screen by looking at it is
    not checking it.
    """
    manifest = ROOT / "tests" / "screen" / "cases.toml"
    if not manifest.exists():
        print("  no screen cases yet")
        return 0

    # The optimised build: a frame is nearly a million pixels converted one at
    # a time, and the debug one turns a three-second check into a minute.
    cargo_build_fast()
    rom = build_rom()
    image, _ = assemble("sw/kernel")
    return screen_cases(rom, image, load_toml(manifest)["case"])


def screen_cases(rom, image, cases, metrics=None):
    """Check scripted frames against the same assertions during tests and benchmarks."""
    sys.path.insert(0, str(ROOT / "tools"))
    from tfont.reader import read as read_screen

    font = ROOT / "sw" / "font" / "screen.tfont"
    failures = 0
    for case in cases:
        name = case["name"]
        shot = BUILD / ("screen-" + re.sub(r"[^a-z0-9]+", "-", name.lower()) + ".ppm")
        command = [
            str(FAST_GUI), "--rom", str(rom), "--disk", str(image),
            "--frames", str(case.get("frames", 4) + (140 if case.get("start_terminal") else 0)), "--screenshot", str(shot),
            "--stats",
        ]
        mouse = case.get("mouse", "")
        if case.get("start_terminal"): mouse = desktop_mouse(mouse)
        command += ["--mouse", mouse]
        started = time.perf_counter()
        result = subprocess.run(
            command,
            capture_output=True,
            input=(desktop_keys(case.get("type", "")) if case.get("start_terminal") else case.get("type", "")).encode("utf-8"),
            timeout=180,
        )
        elapsed = time.perf_counter() - started
        if not shot.exists():
            print(f"  FAIL {name}")
            print(f"       nothing was presented: {result.stderr.decode('utf-8', 'replace').strip()}")
            failures += 1
            continue
        if result.returncode:
            print(f"  FAIL {name}: {result.stderr.decode(errors='replace')}")
            failures += 1
            continue
        if metrics is not None:
            trace = result.stderr.decode(errors="replace")
            if re.search(r"^profile fetches=", trace, re.M):
                shot.with_suffix(".profile").write_text(trace, encoding="utf-8")
            values = {}
            for pattern, keys in [
                (r"first guest frame in (\d+) us", ("first_guest_frame_us",)),
                (r"(\d+) instructions over (\d+) frames", ("instructions", "frames")),
                (r"inspected (\d+) of (\d+) framebuffer", ("inspected_trytes", "available_trytes")),
                (r"wrote (\d+) framebuffer trytes, (\d+) pixels changed", ("written_trytes", "changed_pixels")),
            ]:
                match = re.search(pattern, trace)
                if not match:
                    raise RuntimeError(f"{name}: missing GUI statistics in {trace}")
                values.update(zip(keys, map(int, match.groups())))
            counts = re.search(r"^t27-gui: opcodes (.+)$", trace, re.M)
            if not counts:
                raise RuntimeError(f"{name}: missing GUI opcode counts")
            values["opcodes"] = {op: int(n) for op, n in
                                 (item.split("=") for item in counts[1].split())}
            metrics[name] = {"elapsed_s": elapsed, **values}
        if "busiest" in case:
            report = re.search(rb"(\d+) a frame", result.stderr)
            if not report or int(report.group(1)) > case["busiest"]:
                print(f"  FAIL {name}: instruction budget exceeded: {result.stderr.decode(errors='replace')}")
                failures += 1
                continue
        if "ui_text" in case:
            from ui_reader import locate
            missing = [check["text"] for check in case["ui_text"] if locate(
                shot, check["text"], check.get("area"), check.get("style", 0),
                tuple(check.get("ink", (38, 50, 71)))) is None]
            if missing:
                print(f"  FAIL {name}: proportional text missing: {missing}")
                failures += 1
                continue
            if "screen" not in case and "pixel" not in case:
                print(f"  ok   {name}")
                continue
        # Pixels, for what has no text in it. A picture cannot be read back by
        # matching glyphs, and a case that checked the window's title instead
        # would pass whatever the picture looked like -- including nothing.
        if "pixel" in case:
            wide, _, raw = read_ppm(shot)
            wrong = []
            for x, y, want_r, want_g, want_b in case["pixel"]:
                got_at = (y * wide + x) * 3
                got_rgb = tuple(raw[got_at : got_at + 3])
                # A tolerance, because a channel here is a trit-quantised
                # balanced value and the round trip through it is not exact.
                if max(abs(a - b) for a, b in zip(got_rgb, (want_r, want_g, want_b))) > 12:
                    wrong.append((x, y, got_rgb, (want_r, want_g, want_b)))
            if wrong:
                print(f"  FAIL {name}")
                for x, y, got_rgb, want_rgb in wrong[:4]:
                    print(f"       at {x},{y} the screen is {got_rgb}, wanted {want_rgb}")
                failures += 1
                continue
            if "screen" not in case:
                print(f"  ok   {name}")
                continue

        # Which console to read. The kernel's own comes up in a window at a
        # known place, so a case that says nothing gets that one; a case about
        # a second window says where it is, because only the case knows what it
        # asked for.
        at = tuple(case.get("at", window_origin(case.get("window", 0))))
        if "offset" in case:
            at = (at[0] + case["offset"][0], at[1] + case["offset"][1])
        size = tuple(case.get("size", (63, 23)))
        try:
            got = "\n".join(read_screen(shot, font, at=at, size=size))
        except IndexError:
            # The case asked to read off the edge of the screen, which means the
            # window is not where it thought. That is a failure, not a crash: a
            # suite that stops on the first bad case hides every case after it.
            print(f"  FAIL {name}")
            print(f"       {size[0]}x{size[1]} cells at {at} runs off the screen")
            failures += 1
            continue

        want = case["screen"].rstrip("\n")
        want = "\n".join(line.rstrip() for line in want.split("\n"))
        if got != want:
            print(f"  FAIL {name}")
            print(f"       screen {got!r}")
            print(f"       wanted {want!r}")
            failures += 1
        else:
            print(f"  ok   {name}")
        # Retain the actual frame for visual review and failure diagnosis.

    return 1 if failures else 0


# Ports for the test segment. High, fixed, and used by nothing else here: a
# case that picks a port at random is a case that fails on somebody's machine
# for a reason nobody can reproduce.
NETWORK_PORTS = (9601, 9602)


def _network_with_host(case: dict, emulator: Path, rom: Path, image: Path) -> int:
    """One machine, and this computer as the other end of the wire.

    The far end is `t27-copy`, run exactly as somebody would run it -- so what
    is checked is the binary that ships, not a second implementation kept
    alive for testing. What it checks is that the bytes come back identical: a
    transfer that mangled one word of a real picture would pass a weaker test.
    """
    disk = BUILD / "net-host.timg"
    disk.write_bytes(image.read_bytes())
    said = open(BUILD / "net-host.out", "w+b")
    mine, theirs = NETWORK_PORTS[1], NETWORK_PORTS[0]
    machine = subprocess.Popen(
        [str(emulator), "--rom", str(rom), "--disk", str(disk), "--disk-out", str(disk),
         "--max-steps", "0", "--net", str(theirs), "--net-peer", str(mine),
         "--net-address", "5"],
        stdin=subprocess.PIPE, stdout=said, stderr=subprocess.DEVNULL)
    machine.stdin.write(case["type"].encode("utf-8"))
    machine.stdin.close()
    time.sleep(case.get("head_start", 4))

    def copy(*args) -> tuple[int, str]:
        done = subprocess.run(
            [str(FAST_COPY), "--port", str(mine), "--peer", str(theirs), *args],
            capture_output=True, text=True, timeout=case.get("seconds", 90))
        return done.returncode, (done.stdout + done.stderr).strip()

    trouble = None
    came_back = BUILD / "net-host-back"
    came_back.unlink(missing_ok=True)
    try:
        sent = ROOT / case["send"]
        code, output = copy(str(sent), "t27:" + case["onto"])
        if code:
            trouble = f"sending it up: {output}"
        if trouble is None:
            code, output = copy("t27:" + case["onto"], str(came_back))
            if code:
                trouble = f"reading it back: {output}"
        if trouble is None and came_back.read_bytes() != sent.read_bytes():
            trouble = "what came back is not what went out"
        if trouble is None:
            code, output = copy("--list", "t27:" + case["listing"])
            if code:
                trouble = f"listing it: {output}"
            elif case["expect"] not in output.split():
                trouble = f"{case['expect']} is not in {case['listing']}: {output!r}"
    except subprocess.TimeoutExpired:
        trouble = "t27-copy did not finish"
    finally:
        machine.kill()
        said.close()

    if trouble:
        print(f"  FAIL {case['name']}")
        print(f"       {trouble}")
        transcript = (BUILD / "net-host.out").read_text(encoding="utf-8", errors="replace")
        if transcript.strip():
            print(f"       the machine said {transcript.strip()!r}")
        return 1
    print(f"  ok   {case['name']}")
    return 0


def _dns_and_greeting(name: str, answer: str, greeting: bytes) -> tuple[int, int, list]:
    """Two servers on this computer, for a machine to dial.

    A resolver that answers one name and a host that says one thing. Both are
    here rather than on the internet because a test that needs the internet is
    a test that fails on a train.
    """
    import socketserver  # noqa: PLC0415
    import struct  # noqa: PLC0415
    import threading  # noqa: PLC0415

    octets = bytes(int(part) for part in answer.split("."))

    class Resolver(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            # DNS over TCP: two bytes of length, then the message.
            head = self.request.recv(2)
            if len(head) < 2:
                return
            (length,) = struct.unpack(">H", head)
            query = b""
            while len(query) < length:
                more = self.request.recv(length - len(query))
                if not more:
                    return
                query += more
            (ident,) = struct.unpack(">H", query[:2])
            # The question, copied back as the answer's first record requires,
            # then one A record pointing at the greeting server.
            at = 12
            while query[at] != 0:
                at += 1 + query[at]
            question = query[12 : at + 5]
            body = (
                struct.pack(">HHHHHH", ident, 0x8180, 1, 1, 0, 0)
                + question
                + b"\xc0\x0c"                        # the name, again
                + struct.pack(">HHIH", 1, 1, 60, 4)   # A, IN, a minute, 4 bytes
                + octets
            )
            self.request.sendall(struct.pack(">H", len(body)) + body)

    class Greeter(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            self.request.sendall(greeting)

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    resolver = Server(("127.0.0.1", 0), Resolver)
    greeter = Server(("127.0.0.1", 0), Greeter)
    for server in (resolver, greeter):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    return resolver.server_address[1], greeter.server_address[1], [resolver, greeter]


def _gemini_capsule(page: str, certificate: str = "rsa", clean_shutdown: bool = True, before_response=None) -> tuple[int, list]:
    """A Gemini server on this computer: TLS 1.3, one page, one visitor.

    Python's own TLS, so what is being tested is the client the machine
    wrote -- its handshake, its cipher and its record layer -- against an
    implementation that had nothing to do with it. The certificate beside this
    file is self-signed and lasts a century, because a test that expires is a
    test that fails on a Tuesday.
    """
    import socket  # noqa: PLC0415
    import ssl  # noqa: PLC0415
    import threading  # noqa: PLC0415

    where = ROOT / "tests" / "network" / "tls"
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    if certificate not in ("rsa", "p256"):
        raise ValueError(f"unsupported TLS test certificate: {certificate}")
    prefix = "ec-" if certificate == "p256" else ""
    context.load_cert_chain(where / (prefix + "cert.pem"), where / (prefix + "key.pem"))
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    # Asking for a client certificate, as real capsules do: a client that
    # ignores the request must still answer it, and one that does not is
    # refused with a message that says nothing useful.
    context.verify_mode = ssl.CERT_OPTIONAL

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)

    def serve() -> None:
        while True:
            try:
                raw, _ = listener.accept()
            except OSError:
                return
            raw.settimeout(60)
            try:
                with context.wrap_socket(raw, server_side=True) as tls:
                    request = tls.recv(2048)
                    if before_response is not None:
                        before_response(request)
                    tls.sendall(page.encode("utf-8"))
                    # EOF in Gemini is TLS close_notify. Closing only the TCP
                    # socket would test an interrupted response, not completion.
                    if clean_shutdown:
                        try:
                            tls.unwrap().close()
                        except (ssl.SSLError, OSError):
                            pass  # peer may close TCP after receiving close_notify
            except ssl.SSLError as error:
                print(f"       TLS test server: {error}", flush=True)
            except Exception:
                pass

    threading.Thread(target=serve, daemon=True).start()
    return listener.getsockname()[1], [listener]


def _network_gemini(case: dict, emulator: Path, rom: Path, image: Path) -> int:
    """The machine fetches a page over TLS it encrypted itself."""
    resolver_port, _, servers = _dns_and_greeting(
        case["name_to_resolve"], "127.0.0.1", b""
    )
    capsule_port, more = _gemini_capsule(case["page"], case.get("certificate", "rsa"), case.get("clean_shutdown", True))
    servers += more
    disk = BUILD / "net-gemini.timg"
    disk.write_bytes(image.read_bytes())
    said = open(BUILD / "net-gemini.out", "w+b")
    script = case["type"].format(resolver=resolver_port, port=capsule_port)
    machine = subprocess.Popen(
        [str(emulator), "--rom", str(rom), "--disk", str(disk), "--max-steps", "0"],
        stdin=subprocess.PIPE, stdout=said, stderr=subprocess.DEVNULL)
    machine.stdin.write(script.encode("utf-8"))
    machine.stdin.close()
    try:
        machine.wait(timeout=case.get("seconds", 120))
    except subprocess.TimeoutExpired:
        machine.kill()
    said.flush()
    got = (BUILD / "net-gemini.out").read_text(encoding="utf-8", errors="replace")
    said.close()
    for server in servers:
        if hasattr(server, "shutdown"):
            try:
                server.shutdown()
            except Exception:
                server.close()
    got = got.replace("\r\n", "\n")
    missing = [line for line in case["expect"].strip().splitlines() if line not in got]
    if missing:
        print(f"  FAIL {case['name']}")
        for line in missing:
            print(f"       nothing said {line!r}")
        print("       what it did say:")
        for line in got.strip().splitlines()[:14]:
            print(f"         {line}")
        return 1
    print(f"  ok   {case['name']}")
    return 0


def _network_browsed(case: dict, rom: Path, image: Path) -> int:
    """The browser, in a window, fetching from a capsule on this computer.

    Read back off the pixels like every other graphical case: what is checked
    is that the page arrived, was parsed into lines, and was drawn where a
    person would see it.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    from tfont.reader import read as read_screen  # noqa: PLC0415

    resolver_port, _, servers = _dns_and_greeting(
        case["name_to_resolve"], "127.0.0.1", b""
    )
    capsule_port, more = _gemini_capsule(case["page"], case.get("certificate", "rsa"), case.get("clean_shutdown", True))
    servers += more
    disk = BUILD / "net-browse.timg"
    disk.write_bytes(image.read_bytes())
    shot = BUILD / "net-browse.ppm"
    if shot.exists():
        shot.unlink()
    script = case["type"].format(resolver=resolver_port, port=capsule_port)
    result = subprocess.run(
        [str(FAST_GUI), "--rom", str(rom), "--disk", str(disk),
         "--frames", str(case.get("frames", 1500) + 140), "--screenshot", str(shot)]
        + (["--disk-out", str(disk)] if case.get("persist") else []),
        input=desktop_keys(script).encode("utf-8"), capture_output=True,
        timeout=case.get("seconds", 300))
    for server in servers:
        try:
            server.shutdown()
        except Exception:
            server.close()
    if not shot.exists():
        print(f"  FAIL {case['name']}")
        print(f"       nothing was presented: {result.stderr.decode('utf-8', 'replace')[-200:]}")
        return 1
    font = ROOT / "sw" / "font" / "screen.tfont"
    at = (case["at"][0] + 2, case["at"][1] + 22)
    size = tuple(case["size"])
    got = "\n".join(read_screen(shot, font, at=at, size=size))
    want = case["screen"].strip("\n")
    if got.strip() != want.strip():
        print(f"  FAIL {case['name']}")
        print(f"       screen {got!r}")
        print(f"       wanted {want!r}")
        return 1
    if case.get("private_pins"):
        import mkimage
        tree = mkimage.read_tree(disk.read_bytes())
        pins = tree["data"][1]["system"][1]["browse"][1]
        assert case["name_to_resolve"] in _guest_text(pins, "known-hosts")
        assert "known-hosts" not in tree
    print(f"  ok   {case['name']}")
    return 0


def _network_dialled(case: dict, emulator: Path, rom: Path, image: Path) -> int:
    """The machine dials this computer: a name it has to resolve itself, and a
    host that answers.

    What is being checked is everything above the wire that the guest owns —
    the query it wrote, the reply it took apart, the connection it opened, the
    bytes it read back. The modem carried bytes and knew none of it.
    """
    resolver_port, greeting_port, servers = _dns_and_greeting(
        case["name_to_resolve"], "127.0.0.1", case["greeting"].encode("utf-8")
    )
    disk = BUILD / "net-dial.timg"
    disk.write_bytes(image.read_bytes())
    said = open(BUILD / "net-dial.out", "w+b")
    script = case["type"].format(resolver=resolver_port, port=greeting_port)
    machine = subprocess.Popen(
        [str(emulator), "--rom", str(rom), "--disk", str(disk), "--max-steps", "0"],
        stdin=subprocess.PIPE, stdout=said, stderr=subprocess.DEVNULL)
    machine.stdin.write(script.encode("utf-8"))
    machine.stdin.close()
    try:
        machine.wait(timeout=case.get("seconds", 60))
    except subprocess.TimeoutExpired:
        machine.kill()
    said.flush()
    got = (BUILD / "net-dial.out").read_text(encoding="utf-8", errors="replace")
    said.close()
    for server in servers:
        server.shutdown()
    got = got.replace("\r\n", "\n")
    missing = [line for line in case["expect"].strip().splitlines() if line not in got]
    if missing:
        print(f"  FAIL {case['name']}")
        for line in missing:
            print(f"       nothing said {line!r}")
        print("       what it did say:")
        for line in got.strip().splitlines()[:12]:
            print(f"         {line}")
        return 1
    print(f"  ok   {case['name']}")
    return 0


def cmd_network(argv: list[str]) -> int:
    """Start two machines on one segment and check what each of them said.

    A network cannot be tested with one machine. This is the only part of the
    suite that runs two, which is also why it is a command of its own rather
    than another kind of conformance case.
    """
    manifest = ROOT / "tests" / "network" / "cases.toml"
    if not manifest.exists():
        print("  no network cases yet")
        return 0

    cargo_build_fast()
    rom = build_rom()
    image, _ = assemble("sw/kernel")
    emulator = FAST_CLI

    failures = 0
    for case in load_toml(manifest)["case"]:
        # Two kinds of case: two machines, or a machine and this computer.
        if case.get("kind") == "host":
            failures += _network_with_host(case, emulator, rom, image)
            continue
        if case.get("kind") == "dial":
            failures += _network_dialled(case, emulator, rom, image)
            continue
        if case.get("kind") == "gemini":
            failures += _network_gemini(case, emulator, rom, image)
            continue
        if case.get("kind") == "browse":
            cargo_build_fast()
            failures += _network_browsed(case, rom, image)
            continue
        parts = []
        for which, side in (("first", case["first"]), ("second", case["second"])):
            disk = BUILD / f"net-{which}.timg"
            disk.write_bytes(image.read_bytes())
            parts.append((which, side, disk))

        started = []
        for index, (which, side, disk) in enumerate(parts):
            mine, theirs = NETWORK_PORTS[index], NETWORK_PORTS[1 - index]
            # Output goes to files rather than pipes. A pipe nobody is reading
            # fills up, and a machine blocked writing to one is a machine that
            # has stopped -- which looks exactly like a network that lost the
            # frame, and took an afternoon to tell apart.
            out = open(BUILD / f"net-{which}.out", "w+b")
            started.append((which, side, out, subprocess.Popen(
                [str(emulator), "--rom", str(rom), "--disk", str(disk),
                 "--max-steps", "0", "--net", str(mine), "--net-peer", str(theirs),
                 "--net-address", str(side["address"])],
                stdin=subprocess.PIPE, stdout=out, stderr=open(BUILD / f"net-{which}.err", "wb"))))
            # Closed at once, not left open. With a pipe rather than a
            # terminal the emulator drains stdin until it ends before it runs
            # anything at all -- so a harness that holds the pipe open holds
            # the machine at its first instruction, which looks exactly like a
            # network that lost every frame.
            started[-1][3].stdin.write(side["type"].encode("utf-8"))
            started[-1][3].stdin.close()
            if index == 0:
                time.sleep(case.get("head_start", 4))

        for which, side, out, process in started:
            try:
                process.wait(timeout=case.get("seconds", 60))
            except subprocess.TimeoutExpired:
                process.kill()
            out.flush()
            got = (BUILD / f"net-{which}.out").read_text(encoding="utf-8", errors="replace")
            out.close()
            got = got.replace("\r\n", "\n").strip("\n")
            want = side["stdout"].strip("\n")
            if got != want:
                failures += 1
                print(f"  FAIL {case['name']} — the {which} machine")
                print(f"       said   {got!r}")
                print(f"       wanted {want!r}")
                break
        else:
            print(f"  ok   {case['name']}")

    return 1 if failures else 0


def cmd_package(argv: list[str]) -> int:
    """Everything needed to run T27, in one directory, for somebody who has none
    of this repository.

        do.py package            build/package/t27/ and a .zip beside it

    The emulator and Windows File Transfer launcher are native binaries and need no Python; Python is the
    toolchain that turns `sw/` into the disk image, and it has finished before
    the machine starts. This gathers the programs and data that are needed
    and writes something a person can double-click.

    The image goes in as `system.timg` and is never written to. The run scripts
    copy it to `disk.timg` the first time and use that, so what somebody writes
    survives and there is always a pristine copy to go back to.
    """
    version = tas_module().generated.isa.ISA_VERSION
    cargo_build_fast()
    rom = build_rom()
    image, _ = assemble("sw/kernel")

    out = BUILD / "package" / "t27"
    # Emptied first. A stale binary beside a fresh image is the one failure
    # mode of this command that nobody would notice until it mattered.
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    for source, name in ((FAST_CLI, EXE), (FAST_GUI, GUI_EXE), (FAST_COPY, COPY_EXE), (FAST_TRANSFER, TRANSFER_EXE)):
        if not source.exists():
            sys.exit(f"do.py package: {source} was not built")
        shutil.copy2(source, out / name)
    shutil.copy2(rom, out / "rom.bin")
    shutil.copy2(image, out / "system.timg")

    (out / "run.bat").write_text(RUN_BAT.format(gui=GUI_EXE), encoding="utf-8", newline="\r\n")
    script = out / "run.sh"
    script.write_text(RUN_SH.format(gui=GUI_EXE), encoding="utf-8", newline="\n")
    script.chmod(0o755)
    (out / "README.txt").write_text(
        README.format(
            version=version,
            rule="=" * len(f"T27 {version}"),
            cli=EXE,
            gui=GUI_EXE,
            copy=COPY_EXE,
        ),
        encoding="utf-8",
        newline="\n",
    )

    archive = shutil.make_archive(
        str(BUILD / f"t27-{version}"), "zip", root_dir=out.parent, base_dir="t27"
    )
    total = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"  {out.relative_to(ROOT).as_posix()}/  ({total // 1024} KB, {len(list(out.iterdir()))} files)")
    print(f"  {Path(archive).relative_to(ROOT).as_posix()}")
    return 0


# Where the tool listens and where it expects the machine, when nobody says.
# A machine started `--net 9001 --net-peer 9002` and this started with nothing
# find each other, which is the case worth making effortless.
COPY_PORT = 9002
COPY_PEER = 9001


def cmd_transfer(argv: list[str]) -> int:
    """Open the Windows host File Transfer window (guest: launcher > File Transfer)."""
    cargo_build_fast()
    return subprocess.call([str(FAST_TRANSFER), *argv])


def cmd_copy(argv: list[str]) -> int:
    """Move a file between this computer and a machine that is running `share`.

        do.py copy notes.txt t27:/notes.txt      onto the machine
        do.py copy t27:/system/testcard.png .    off it
        do.py copy --list t27:/system            what is there
        do.py copy --who                         which machines answer

    A thin wrapper around `t27-copy`, which is a native binary so that the
    archive `do.py package` makes can move files too. This exists so that
    somebody working in the repository does not have to know where the build
    put it; everything it does, the binary does.
    """
    cargo_build_fast()
    return subprocess.call([str(FAST_COPY), *argv])


def cmd_assembler(argv: list[str]) -> int:
    """Assemble a program on the machine and compare it with the host's.

        do.py assembler [program]...      (default: sw/user/cat)

    sw/user/asm is a second assembler: the same tables out of spec/, the same
    two passes, written in the language and running on the machine. The only
    test worth having for it is the strict one -- assemble the same source both
    ways and compare every tryte -- because "it produced a program that runs"
    is satisfied by a program that runs differently.

    The disk it runs on carries the kernel, a shell, the assembler and the
    source, and nothing else: a program's own assembly is a few thousand
    sectors of text and the full system leaves a hundred and sixty free.
    """
    targets = argv or ["sw/user/cat", "sw/boot"]
    cargo_build_fast()
    rom = build_rom()
    tas = tas_module()
    isa = tas.generated.isa
    sys.path.insert(0, str(ROOT / "tools"))
    import mkimage  # noqa: PLC0415

    build_texe("sw/kernel")
    for helper in ("sh", "asm"):
        build_texe(str(USER / helper))
    kernel = (BUILD / "kernel.texe").read_bytes()
    tools = [(helper, (BUILD / f"{helper}.texe").read_bytes()) for helper in ("sh", "asm")]
    emulator = FAST_CLI

    failures = 0
    for target in targets:
        name, paths = program_sources(target)
        sources = [
            (path.as_posix(), path.read_text(encoding="utf-8"))
            for path in compile_language(paths)
        ]
        # The boot ROM is the one thing here that is not a program: a flat
        # image at address zero, because the first code to run has nothing
        # to read a header with.
        flat = Path(target).resolve() == BOOT.resolve()
        image = mkimage.build(kernel, tools, [])
        on_disk = []
        for i, (_, text) in enumerate(sources):
            leaf = f"src{i}.tasm"
            on_disk.append(f"/{mkimage.ADDED}/{leaf}")
            image = mkimage.install(
                image, leaf, mkimage._words([ord(c) for c in text]), False
            )
        disk = BUILD / "assembler.timg"
        disk.write_bytes(image)
        after = BUILD / "assembler-after.timg"
        flag = "--flat " if flat else ""
        command = "asm " + flag + " ".join(on_disk) + " built\n"
        result = subprocess.run(
            [str(emulator), "--rom", str(rom), "--disk", str(disk),
             "--disk-out", str(after), "--max-steps", "0"],
            input=command.encode(), capture_output=True, timeout=3600,
        )
        origin = isa.ROM_BASE if flat else isa.PROGRAM_BASE
        assembler, memory = tas.assemble_sources(sources, origin=origin)
        if flat:
            want = tas.to_image(memory)
        else:
            want = mkimage._sectored(tas.to_texe(memory, assembler.entry()))
        tree = mkimage.read_tree(after.read_bytes())
        got = bytes(tree["built"][1]) if "built" in tree else b""
        lines = sum(text.count("\n") for _, text in sources)
        if got == bytes(want):
            print(f"  ok   {name} \u2014 {lines} lines, every tryte")
            continue
        failures += 1
        print(f"  FAIL {name} \u2014 guest {len(got)} bytes, host {len(want)} bytes")
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                print(f"       first difference at tryte {i // 2} (word {i // 6})")
                break
        for line in result.stdout.decode(errors="replace").splitlines():
            if line.startswith("asm:"):
                print(f"       {line}")
    return 1 if failures else 0


def _guest_disk(helpers: list[str], files: list[tuple[str, str]]):
    """A disk with the kernel, a shell, the tools named, and some sources.

    Nothing else: a program's own assembly runs to thousands of sectors and
    the full system leaves a hundred and sixty free.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import mkimage  # noqa: PLC0415

    build_texe("sw/kernel")
    for helper in helpers:
        build_texe(str(USER / helper))
    kernel = (BUILD / "kernel.texe").read_bytes()
    tools = [(h, (BUILD / f"{h}.texe").read_bytes()) for h in helpers]
    image = mkimage.build(kernel, tools, [])
    for leaf, text in files:
        image = mkimage.install(
            image, leaf, mkimage._words([ord(c) for c in text]), False
        )
    return image


def _guest_run(image: bytes, script: str, name: str) -> tuple[str, dict]:
    """Boot that disk, type that, and read the disk back."""
    sys.path.insert(0, str(ROOT / "tools"))
    import mkimage  # noqa: PLC0415

    cargo_build_fast()
    rom = build_rom()
    disk, after = BUILD / f"{name}.timg", BUILD / f"{name}-after.timg"
    disk.write_bytes(image)
    emulator = FAST_CLI
    said = subprocess.run(
        [str(emulator), "--rom", str(rom), "--disk", str(disk),
         "--disk-out", str(after), "--max-steps", "0", "--stats"],
        input=script.encode(), capture_output=True, timeout=7200,
    )
    (BUILD / f"{name}.stats").write_text(said.stderr.decode(errors="replace"), encoding="utf-8")
    (BUILD / f"{name}.out").write_text(said.stdout.decode(errors="replace"), encoding="utf-8")
    if said.returncode:
        raise RuntimeError(f"guest emulator failed; see build/{name}.stats")
    return said.stdout.decode(errors="replace"), mkimage.read_tree(after.read_bytes())


def _guest_text(tree: dict, name: str) -> str:
    """A text file the guest wrote, back as characters."""
    sys.path.insert(0, str(ROOT / "tools"))
    import mkimage  # noqa: PLC0415

    if name not in tree:
        return ""
    raw = tree[name][1]
    return "".join(chr(mkimage._word_at(raw, i)) for i in range(len(raw) // 6))


def cmd_compiler(argv: list[str]) -> int:
    """Compile a program on the machine and compare it with the host's.

        do.py compiler [program]...      (default: sw/user/cat)

    sw/user/comp is a second compiler: the same passes, the same peepholes,
    the same register plan and the same label numbering, written in the
    language and running on the machine. The two must emit the same assembly
    character for character, and this is what says whether they do.

    Both are given the *guest's* file names, because a `.line` directive names
    the file it came from and the two would otherwise differ on every line
    that mentions one.
    """
    targets = argv or ["sw/user/cat"]
    tcomp = tcomp_module()
    failures = 0
    for target in targets:
        name, paths = program_sources(target)
        language = [path for path in paths if path.suffix == ".t27"]
        pairs = [
            (f"/apps/src{i}.t27", path.read_text(encoding="utf-8"))
            for i, path in enumerate(language)
        ]
        image = _guest_disk(["sh", "comp"], [(leaf[6:], text) for leaf, text in pairs])
        script = compiler_command(paths) + " ".join(leaf for leaf, _ in pairs) + " built.tasm\n"
        said, tree = _guest_run(image, script, "compiler")
        got = _guest_text(tree, "built.tasm")
        want = tcomp.compile_sources(pairs, prune=closed_program(paths))
        lines = sum(text.count("\n") for _, text in pairs)
        if got == want:
            print(f"  ok   {name} \u2014 {lines} lines, every character")
            continue
        failures += 1
        print(f"  FAIL {name} \u2014 guest {len(got)} characters, host {len(want)}")
        for i, (x, y) in enumerate(zip(want.split("\n"), got.split("\n"))):
            if x != y:
                print(f"       line {i + 1}\n         host  {x!r}\n         guest {y!r}")
                break
        for line in said.splitlines():
            if line.startswith(("comp:", "kernel:", "out of memory")):
                print(f"       {line}")
    return 1 if failures else 0


def cmd_selfhost(argv: list[str]) -> int:
    """The machine builds its own compiler, and we compare it with ours.

        do.py selfhost

    The whole loop on the guest: `comp` compiles the compiler's own source,
    `asm` assembles what it wrote, and the program that comes out is compared
    with the one this build shipped. Byte for byte, or it is not a fixpoint.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import mkimage  # noqa: PLC0415

    name, paths = program_sources("sw/user/comp")
    files, language, assembly = [], [], []
    for i, path in enumerate(paths):
        leaf = f"src{i}.t27" if path.suffix == ".t27" else path.name
        (language if path.suffix == ".t27" else assembly).append("/apps/" + leaf)
        files.append((leaf, path.read_text(encoding="utf-8")))
    image = _guest_disk(["sh", "comp", "asm"], files)
    script = (
        compiler_command(paths) + " ".join(language) + " self.tasm\n"
        + "asm self.tasm " + " ".join(assembly) + " comp2\n"
    )
    said, tree = _guest_run(image, script, "selfhost")
    if "comp2" not in tree:
        print("  FAIL the machine did not get as far as writing a program")
        for line in said.splitlines():
            if line.startswith(("comp:", "asm:")):
                print(f"       {line}")
        return 1
    got = bytes(tree["comp2"][1])
    want = mkimage._sectored((BUILD / "comp.texe").read_bytes())
    if got == want:
        print(f"  ok   the compiler the machine built is the one it was given"
              f" \u2014 {len(want)} bytes")
        return 0
    print(f"  FAIL guest {len(got)} bytes, shipped {len(want)}")
    for i in range(min(len(got), len(want))):
        if got[i] != want[i]:
            print(f"       first difference at tryte {i // 2}")
            break
    return 1


def cmd_image(argv: list[str]) -> int:
    """The machine lays out a disk, and the disk boots.

        do.py image

    Two checks. The first compares the disk the machine writes with the one
    tools/mkimage writes from the same pieces, byte for byte. The second is
    the whole toolchain in one run: `comp` compiles a program from source,
    `asm` assembles it, `mkimg` puts it on a blank disk with a kernel and a
    shell, and then that disk is booted and the program run.

    The disk goes on the second drive rather than into a file because a disk
    and a disk image are the same size -- the drive the machine is running
    from could never hold another one.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import mkimage  # noqa: PLC0415

    tas = tas_module()
    isa = tas.generated.isa
    wanted = ["sh", "ls", "cat", "echo"]
    build_texe("sw/kernel")
    for helper in ["mkimg", "comp", "asm"] + wanted:
        build_texe(str(USER / helper))
    kernel = (BUILD / "kernel.texe").read_bytes()

    def texe(name: str) -> bytes:
        return (BUILD / f"{name}.texe").read_bytes()

    # ── the same disk, laid out twice ──
    image = mkimage.build(kernel, [(h, texe(h)) for h in ("sh", "mkimg")], [])
    # Sectored, because that is the shape a kernel has on a disk and the shape
    # the guest's own assembler writes.
    image = mkimage.install(image, "kernel.texe", mkimage._sectored(kernel), False)
    for helper in wanted:
        image = mkimage.install(image, helper, texe(helper), True)
    script = "mkimg /apps/kernel.texe " + " ".join(f"/apps/{h}" for h in wanted) + "\n"
    made = _guest_run_blank(image, script, "image")
    want = mkimage.build(kernel, [(h, texe(h)) for h in wanted], [])
    failures = 0
    if made == want:
        print(f"  ok   the disk the machine wrote is the one mkimage writes"
              f" \u2014 {len(want)} bytes")
    else:
        failures += 1
        print(f"  FAIL machine {len(made)} bytes, host {len(want)}")
        for i in range(min(len(made), len(want))):
            if made[i] != want[i]:
                print(f"       first difference at tryte {i // 2}"
                      f" (sector {i // 2 // isa.SECTOR_TRYTES})")
                break

    # ── and the whole way from source ──
    _, paths = program_sources(str(USER / "echo"))
    image = mkimage.build(kernel, [(h, texe(h)) for h in ("sh", "comp", "asm", "mkimg")], [])
    # Sectored, because that is the shape a kernel has on a disk and the shape
    # the guest's own assembler writes.
    image = mkimage.install(image, "kernel.texe", mkimage._sectored(kernel), False)
    language, assembly = [], []
    for i, path in enumerate(paths):
        leaf = f"src{i}.t27" if path.suffix == ".t27" else path.name
        (language if path.suffix == ".t27" else assembly).append("/apps/" + leaf)
        image = mkimage.install(
            image, leaf, mkimage._words([ord(c) for c in path.read_text(encoding="utf-8")]),
            False,
        )
    # The shell it copies is the one it is running: a program on the disk is
    # a file like any other, and the new disk wants it under the name the
    # kernel looks for.
    script = (
        compiler_command(paths) + " ".join(language) + " echo.tasm\n"
        + "asm echo.tasm " + " ".join(assembly) + " echo\n"
        + "mkimg /apps/kernel.texe echo /system/sh\n"
    )
    made = _guest_run_blank(image, script, "image-source")
    (BUILD / "made.timg").write_bytes(made)

    cargo_build_fast()
    rom = build_rom()
    emulator = FAST_CLI
    said = subprocess.run(
        [str(emulator), "--rom", str(rom), "--disk", str(BUILD / "made.timg"),
         "--max-steps", "0"],
        input=b"echo it works\n", capture_output=True, timeout=600,
    ).stdout.decode(errors="replace")
    if "it works" in said.split("echo it works", 1)[-1]:
        print("  ok   a program built from source, on a disk the machine laid out,"
              " ran when it was booted")
    else:
        failures += 1
        print("  FAIL the disk built from source did not run what was on it")
        print("       " + said.replace("\n", " | ")[-300:])
    return 1 if failures else 0


def _guest_run_blank(image: bytes, script: str, name: str) -> bytes:
    """Boot with a blank disk in the second drive; hand back what was written."""
    from tas.generated import isa  # noqa: PLC0415

    cargo_build_fast()
    rom = build_rom()
    disk, out = BUILD / f"{name}.timg", BUILD / f"{name}-made.timg"
    disk.write_bytes(image)
    emulator = FAST_CLI
    said = subprocess.run(
        [str(emulator), "--rom", str(rom), "--disk", str(disk),
         "--blank", str(isa.SECTORS), "--blank-out", str(out), "--max-steps", "0"],
        input=script.encode(), capture_output=True, timeout=7200,
    )
    for line in said.stdout.decode(errors="replace").splitlines():
        if line.startswith(("mkimg:", "comp:", "asm:")):
            print(f"       {line}")
    return out.read_bytes()


def cmd_rebuild(argv: list[str]) -> int:
    """The machine rebuilds the whole system from source, and it boots.

        do.py rebuild

    Every program and the kernel, compiled and assembled on the guest and laid
    onto a blank disk by `mkimg`. Then that disk is booted and used. Minutes,
    not seconds -- it is nine hundred thousand words of source through a
    compiler running on a ternary machine. It is included in full verification.

    What it needs from the host is the sources and nothing else: no compiler,
    no assembler, no image builder. The disk it starts from carries the
    toolchain the last build produced, and the disk it finishes with carries
    the one it just made.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import mkimage  # noqa: PLC0415

    from tas.generated import isa  # noqa: PLC0415

    reference, _ = assemble("sw/kernel")
    reference_bytes = reference.read_bytes()
    (BUILD / "rebuild-reference.timg").write_bytes(reference_bytes)
    tools = ["sh", "comp", "asm", "mkimg", "rm", "ls", "mkdir"]
    for helper in tools:
        build_texe(str(USER / helper))
    kernel = (BUILD / "kernel.texe").read_bytes()
    image = mkimage.build(
        kernel, [(h, (BUILD / f"{h}.texe").read_bytes()) for h in tools], system_files()
    )

    # Everything to build, in the order a disk wants it: the kernel first,
    # because it is the one thing that is not a program.
    targets = ["sw/kernel"] + [
        str(d) for d in sorted(
            [p for p in USER.iterdir() if p.is_dir()] + [p for p in APP.iterdir() if p.is_dir()],
            key=lambda p: p.name,
        )
    ]
    script, made = ["mkdir /build", "cd /build"], []
    seen: dict[str, str] = {}
    for target in targets:
        name, paths = program_sources(target)
        language, assembly = [], []
        for path in paths:
            leaf = seen.get(str(path))
            if leaf is None:
                leaf = f"s{len(seen)}{path.suffix}"
                seen[str(path)] = leaf
                image = mkimage.install(
                    image, leaf,
                    mkimage._words([ord(c) for c in path.read_text(encoding="utf-8")]),
                    False,
                )
            (language if path.suffix == ".t27" else assembly).append("/apps/" + leaf)
        out = "kernel.texe" if target == "sw/kernel" else name
        made.append(out)
        script.append(compiler_command(paths) + " ".join(language) + " w.tasm")
        script.append("asm w.tasm " + " ".join(assembly) + " " + out)
        script.append("rm w.tasm")
    # The data files come across as they are: a font is a font.
    data = [f"/system/{leaf}" for leaf, _ in system_files()]
    manifest = "\n".join(made[1:] + data) + "\n"
    image = mkimage.install(image, "build-files", mkimage._words([ord(c) for c in manifest]), False)
    script.append("mkimg kernel.texe --manifest /apps/build-files")
    script.append("ls")
    # This is automation, not an interactive session: stop on the first failed
    # command and avoid persisting hundreds of build commands in shell history.
    image = mkimage.install(image, "rebuild-script",
        mkimage._words([ord(c) for c in "\n".join(script) + "\n"]), False)

    disk = BUILD / "rebuild.timg"
    disk.write_bytes(image)
    cargo_build_fast()
    rom = build_rom()
    emulator = FAST_CLI
    out = BUILD / "rebuilt.timg"
    out.unlink(missing_ok=True)
    print(f"  {len(made)} images to build, from {len(seen)} files of source")
    started = time.time()
    said = subprocess.run(
        [str(emulator), "--rom", str(rom), "--disk", str(disk),
         "--blank", str(isa.SECTORS), "--blank-out", str(out),
         "--max-steps", "0", "--stats"],
        input=b"sh -e /apps/rebuild-script\nexit\n", capture_output=True, timeout=14400,
    )
    spoke = said.stdout.decode(errors="replace")
    (BUILD / "rebuild.out").write_text(spoke, encoding="utf-8")
    (BUILD / "rebuild.stats").write_text(said.stderr.decode(errors="replace"), encoding="utf-8")
    trouble = [l for l in spoke.splitlines() if l.startswith(("comp:", "asm:", "mkimg:", "rm:"))]
    for line in trouble[:10]:
        print(f"       {line}")
    for line in said.stderr.decode(errors="replace").splitlines():
        if "instructions" in line:
            print(f"  {time.time() - started:.0f} s, {line.strip()}")

    # And the strict half of it: the disk the machine built against the disk
    # this build produced. Every program on it was compiled and assembled by
    # the machine; if the toolchain is the same toolchain, they are the same
    # disk. It was not, once -- every data file came out marked runnable,
    # because a permission is a trit and the code asked whether it was not
    # zero. The disk booted perfectly well either way.
    if said.returncode or trouble or not out.exists():
        print("  FAIL guest rebuild did not complete")
        return 1
    if reference_bytes == out.read_bytes():
        print(f"  ok   what it built is what this build produced"
              f" — {len(reference_bytes)} bytes, identical")
    else:
        print("  FAIL guest disk differs from fresh build/rebuild-reference.timg")
        return 1

    # And now the only question worth asking about a disk: does it work?
    booted = subprocess.run(
        [str(emulator), "--rom", str(rom), "--disk", str(out), "--max-steps", "0"],
        input=b"ls /system\necho the system this machine built\n",
        capture_output=True, timeout=600,
    )
    check = booted.stdout.decode(errors="replace")
    if booted.returncode == 0 and "the system this machine built" in check.split("echo", 1)[-1] and "comp" in check:
        print(f"  ok   the system it built boots and runs \u2014 {out}")
        return 0
    print("  FAIL what it built did not come up")
    print("       " + check.replace("\n", " | ")[-400:])
    return 1


def cmd_soak(argv: list[str]) -> int:
    """soak: one wall hour of guest workloads, editor latency and reboot checks."""
    if argv:
        print("usage: do.py soak")
        return 2
    return subprocess.call([sys.executable, "-u", str(ROOT / "tests/reliability/soak.py")], cwd=ROOT)


def python_tests() -> int:
    # GUI and headless runs can use different Windows accounts. Never share
    # pytest's numbered temp directories or cache between concurrent suites.
    BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD, prefix="pytest-") as scratch:
        return subprocess.call(
            [sys.executable, "-m", "pytest", "-q", "--no-header",
             "--basetemp", str(Path(scratch) / "tmp"), "-p", "no:cacheprovider",
             "tas", "tcomp", "mkimage"], cwd=ROOT / "tools")


def cmd_test(argv: list[str]) -> int:
    """test [fast|integration|full]: cumulative verification; default full."""
    group = argv[0] if argv else "full"
    if len(argv) > 1 or group not in ("fast", "integration", "full"):
        print("usage: do.py test [fast|integration|full]")
        return 2
    stages = [
        ("spec", lambda: cmd_check([])),
        ("rust", lambda: cargo("test", "--quiet", "--locked")),
        ("python", python_tests),
    ]
    integration = [
        ("conformance", lambda: cmd_conformance([])),
        ("screen", lambda: cmd_screen([])),
        ("network", lambda: cmd_network([])),
        ("terminal commands", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/terminal.py")], cwd=ROOT)),
        ("terminal editor", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/terminal_editor.py")], cwd=ROOT)),
        ("guest transfer progress", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/transfer_progress.py")], cwd=ROOT)),
        ("host file transfer", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/transfer.py")], cwd=ROOT)),
        ("GUI file workflow", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/gui_files.py")], cwd=ROOT)),
        ("GUI calculator", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/gui_calc.py")], cwd=ROOT)),
        ("GUI application workflows", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/gui_applications.py")], cwd=ROOT)),
        ("GUI reported issues", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/gui_feedback.py")], cwd=ROOT)),
        ("GUI input backpressure", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/gui_input.py")], cwd=ROOT)),
        ("delayed browser input", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/input_browse.py")], cwd=ROOT)),
        ("PNG decoding", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/png.py")], cwd=ROOT)),
        ("GUI reading", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/gui_reading.py")], cwd=ROOT)),
        ("terminal presentation", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/terminal_graphical.py")], cwd=ROOT)),
        ("terminal shell", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/terminal_shell.py")], cwd=ROOT)),
        ("guest reliability", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/run.py")], cwd=ROOT)),
        ("P-256 vectors", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/p256.py")], cwd=ROOT)),
        ("RSA vectors", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/rsa.py")], cwd=ROOT)),
        ("compiler semantics", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/semantics.py")], cwd=ROOT)),
        ("resource lifecycle", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/resources.py")], cwd=ROOT)),
        ("independent modems", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/modems.py")], cwd=ROOT)),
        ("local IPC and readiness", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/ipc.py")], cwd=ROOT)),
        ("delegated documents", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/documents.py")], cwd=ROOT)),
        ("guest session", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/session_manager.py")], cwd=ROOT)),
        ("session restart and reboot", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/session_graphical.py")], cwd=ROOT)),
        ("native pixel handoff", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/pixels.py")], cwd=ROOT)),
        ("graphical application cooperation", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/cooperation_graphical.py")], cwd=ROOT)),
        ("text boundaries", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/textconv.py")], cwd=ROOT)),
        ("large documents", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/large_document.py")], cwd=ROOT)),
        ("directory search", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/search.py")], cwd=ROOT)),
        ("guest workstation", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/workstation.py")], cwd=ROOT)),
        ("guest development", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/development.py")], cwd=ROOT)),
        ("GUI contracts", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/gui_core.py")], cwd=ROOT)),
        ("desktop workflows", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/gui_workflows.py")], cwd=ROOT)),
        ("desktop recovery and overflow", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/gui_desktop.py")], cwd=ROOT)),
        ("restricted desktop", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/desktop.py")], cwd=ROOT)),
        ("editor latency", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/responsiveness.py")], cwd=ROOT)),
        ("guest shell", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/shell.py")], cwd=ROOT)),
        ("guest crash reports", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/crashes.py")], cwd=ROOT)),
        ("terminal cancellation", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/cancellation.py")], cwd=ROOT)),
        ("filesystem recovery", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/recovery.py")], cwd=ROOT)),
        ("storage faults", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/storagefault.py")], cwd=ROOT)),
        ("journal recovery", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/journal.py")], cwd=ROOT)),
        ("ABI compatibility", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/compatibility.py")], cwd=ROOT)),
        ("system updates", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/updates.py")], cwd=ROOT)),
        ("complete guest session", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/session.py")], cwd=ROOT)),
        ("mixed workload", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/mixed.py")], cwd=ROOT)),
        ("power interruption", lambda: subprocess.call(
            [sys.executable, str(ROOT / "tests/reliability/powercut.py")], cwd=ROOT)),
        ("assembler", lambda: cmd_assembler([])),
        ("compiler", lambda: cmd_compiler(["sw/user/cat", "sw/kernel"])),
        ("images", lambda: cmd_image([])),
    ]
    full = [
        ("WASM execution", lambda: cmd_wasm([])),
        ("self-hosting", lambda: cmd_selfhost([])),
        ("system reproduction", lambda: cmd_rebuild([])),
    ]
    if group != "fast": stages += integration
    if group == "full": stages += full
    skipped = ([name for name, _ in integration] if group == "fast" else [])
    if group != "full": skipped += [name for name, _ in full]
    failures = []
    for name, run in stages:
        print(f"\n{name}", flush=True)
        started = time.monotonic()
        try:
            rc = run()
        except (Exception, SystemExit) as error:
            print(f"  FAIL {name}: {error}")
            rc = 1
        print(f"  {name}: {time.monotonic() - started:.1f}s", flush=True)
        if rc: failures.append(name)
    if skipped: print("\nNot requested: " + ", ".join(skipped))
    print("\nFAILED: " + ", ".join(failures) if failures else f"\nok ({group})")
    return int(bool(failures))


def cmd_fuzz(argv: list[str]) -> int:
    """Soak the differential fuzzer: do.py fuzz [rounds] [seed]."""
    env = dict(os.environ)
    if argv:
        env["T27_FUZZ_ROUNDS"] = argv[0]
    if len(argv) > 1:
        env["T27_FUZZ_SEED"] = argv[1]
    return cargo(
        "test",
        "--release",
        "differential_soak",
        "--",
        "--ignored",
        "--nocapture",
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


def cmd_install(argv: list[str]) -> int:
    """Put a program or a file on the disk `boot` keeps, without rebuilding it.

        do.py install sw/user/hello          a program, built first
        do.py install notes.txt              a file, as it is
        do.py install --name n picture.tpx   under a different name
        do.py install --list                 what is installed
        do.py install --remove hello         and out again

    Everything the build produces lives in one directory that is replaced
    wholesale on every boot; this writes to the other one, which never is. That
    is the whole difference between a program that came with the system and a
    program somebody added, and it is a difference the disk records rather than
    a list anybody maintains.
    """
    sys.path.insert(0, str(ROOT / "tools"))
    import mkimage  # noqa: PLC0415

    disk = BUILD / "disk.timg"
    if not disk.exists():
        # Installing into a disk nobody has booted yet is reasonable; the one
        # the build just made is the right starting point.
        built = BUILD / "kernel.timg"
        if not built.exists():
            assemble("sw/kernel")
        disk.parent.mkdir(parents=True, exist_ok=True)
        disk.write_bytes(built.read_bytes())

    try:
        if "--list" in argv:
            for name, runnable in mkimage.installed(disk.read_bytes()):
                print(f"  {name}{' (runs)' if runnable else ''}")
            return 0
        if "--remove" in argv:
            rest = argv[argv.index("--remove") + 1 :]
            if not rest:
                sys.exit("do.py install --remove: which one?")
            disk.write_bytes(mkimage.remove(disk.read_bytes(), rest[0]))
            print(f"  removed {rest[0]}")
            return 0

        name = None
        if "--name" in argv:
            at = argv.index("--name")
            name = argv[at + 1]
            argv = argv[:at] + argv[at + 2 :]
        if not argv:
            sys.exit("do.py install: what?")

        source = Path(argv[0])
        if source.is_dir() or (ROOT / argv[0]).is_dir():
            # A directory under sw/ is a program: build it, then install what
            # came out, so `install` and `boot` are running the same code.
            built_name, texe, _ = build_texe(argv[0])
            data, runs = texe, True
            name = name or built_name
        else:
            if not source.exists():
                sys.exit(f"do.py install: no {source}")
            raw = source.read_bytes()
            # A .texe is already in this machine's units; anything else is a
            # host file and arrives a word a byte.
            runs = mkimage.is_program(raw)
            data = raw if runs else mkimage.from_host_bytes(raw)
            name = name or source.stem
        disk.write_bytes(mkimage.install(disk.read_bytes(), name, data, runs))
    except mkimage.ImageError as error:
        sys.exit(f"do.py install: {error}")
    print(f"  installed {name}{' (runs)' if runs else ''} on {disk.name}")
    return 0


COMMANDS = {
    "gen": cmd_gen,
    "install": cmd_install,
    "copy": cmd_copy,
    "transfer": cmd_transfer,
    "check": cmd_check,
    "asm": cmd_asm,
    "run": cmd_run,
    "boot": cmd_boot,
    "gui": cmd_gui,
    "shots": cmd_shots,
    "wasm": cmd_wasm,
    "conformance": cmd_conformance,
    "screen": cmd_screen,
    "network": cmd_network,
    "assembler": cmd_assembler,
    "compiler": cmd_compiler,
    "selfhost": cmd_selfhost,
    "image": cmd_image,
    "rebuild": cmd_rebuild,
    "test": cmd_test,
    "soak": cmd_soak,
    "fuzz": cmd_fuzz,
    "package": cmd_package,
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
        print("\nMore arrive as epochs need them — see docs/ROADMAP.md.")
        return 0

    command, rest = argv[0], argv[1:]
    if command not in COMMANDS:
        print(f"unknown command: {command}", file=sys.stderr)
        print(f"available: {', '.join(COMMANDS)}", file=sys.stderr)
        return 2

    return COMMANDS[command](rest)


if __name__ == "__main__":
    raise SystemExit(main())
