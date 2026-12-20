"""Build and run the optional T27 DOOM game on a separate disk."""

import argparse
from contextlib import nullcontext
import hashlib
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import do
import mkimage


def pack(data):
    """Length in octets followed by unsigned little-endian groups of five."""
    out = bytearray(mkimage._words([len(data)]))
    for pos in range(0, len(data), 50000):
        end = min(pos + 50000, len(data))
        out.extend(mkimage._words([int.from_bytes(data[i:i + 5], "little")
                                   for i in range(pos, end, 5)]))
    return bytes(out)


def build(wad):
    do.BUILD.mkdir(parents=True, exist_ok=True)
    rom = do.build_rom()
    kernel = do.build_texe("sw/kernel")[1]
    shell = do.build_texe("sw/user/sh")[1]
    viewer = do.build_texe("sw/optional/doom")[1]
    files = [(name, data) for name, data in do.system_files() if name in ("screen", "ui.font")]
    image = mkimage.build(kernel, [("sh", shell)], files)
    image = mkimage.install(image, "doom", viewer, True)
    image = mkimage.install(image, "doom.wad", pack(wad), False)
    disk = do.BUILD / "doom.timg"
    disk.write_bytes(image)
    return rom, disk


def play_disk(wad):
    """Keep play sessions isolated from verification builds and other WADs."""
    return ROOT / "_local" / "doom-saves" / (hashlib.sha256(wad).hexdigest() + ".timg")


def carry_save(disk, previous):
    """Carry the guest checkpoint and control bindings onto the fresh disk."""
    if not previous.exists():
        return
    apps = mkimage.read_tree(previous.read_bytes())[mkimage.ADDED][1]
    image = disk.read_bytes()
    for name, limit in (("doom.sav", 600000), ("doom.cfg", 60)):
        if name in apps:
            entry = apps[name]
            if entry[0] != "file" or entry[2] or len(entry[1]) > limit:
                raise mkimage.ImageError(f"invalid {name} entry")
            image = mkimage.install(image, name, entry[1], False)
    disk.write_bytes(image)


def check_ok(output):
    return (b"WAD check passed" in output.splitlines()
            and b"bye" in output.splitlines()
            and b"died:" not in output and b"[-1]" not in output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wad", nargs="?", type=Path, default=ROOT / "_local/DOOM.WAD")
    parser.add_argument("--map", type=str.upper, help="open the developer viewer at a map such as E1M1")
    parser.add_argument("--music", action="store_true", help="enable music through the Windows MIDI device")
    parser.add_argument("--sound", action="store_true", help="play WAD effects via Windows loopback audio")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--build-only", action="store_true")
    mode.add_argument("--check", action="store_true", help="inspect all maps in the guest")
    args = parser.parse_args()
    if args.map is not None and not re.fullmatch(r"E[1-9]M[1-9]", args.map):
        parser.error("expected a map name such as E1M1")
    do.require_conda_env()
    if not do.build_tag:
        do.BUILD = ROOT / "build" / "doom"
    if not args.wad.is_file():
        parser.error(f"provide an IWAD file (missing {args.wad})")
    if args.wad.stat().st_size > 60_000_000:
        parser.error("IWAD exceeds the optional disk budget")
    try:
        wad = args.wad.read_bytes()
        rom, disk = build(wad)
        if not args.check and not args.build_only:
            previous = play_disk(wad)
            previous.parent.mkdir(parents=True, exist_ok=True)
            carry_save(disk, previous)
    except mkimage.ImageError as exc:
        parser.error(str(exc))
    print(f"Local disk {disk}", flush=True)
    if args.build_only:
        return 0
    do.cargo_build_fast()
    flags = ["--rom", str(rom), "--disk", str(disk)]
    if args.check:
        run = subprocess.run([str(do.FAST_CLI), *flags, "--max-steps", "1000000000", "--stats"],
                             input=b" doom check\n exit\n", stdout=subprocess.PIPE)
        sys.stdout.buffer.write(run.stdout)
        return run.returncode or int(not check_ok(run.stdout))
    if args.map:
        print("Developer viewer. F freezes enemies, Esc exits.", flush=True)
    else:
        print("Choose New game or Continue. Esc opens the pause menu.", flush=True)
    flags.extend(["--disk-out", str(previous)])
    import doom_sound
    import doom_midi
    try:
        with doom_midi.output() if args.music else nullcontext(None) as midi:
            audio = doom_sound.player(wad, midi=midi) if args.sound or midi else nullcontext(0)
            with audio as port:
                mode = "both" if args.sound else "music"
                if not midi:
                    mode = "effects"
                command = f"doom {args.map or 'play'} persist {port} {mode}\n"
                return subprocess.run([str(do.FAST_GUI), *flags], input=command.encode()).returncode
    except (ImportError, OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
