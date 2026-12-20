"""Build and run the optional T27 DOOM game on a separate disk."""

import argparse
from contextlib import nullcontext
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import do
import mkimage


def demo_start(data):
    """Validate a classic single-player 1.9 .lmp before opening the desktop."""
    if (not 18 <= len(data) <= 131072 or (len(data) - 14) % 4 or data[-1] != 128
            or data[0] != 109 or data[1] > 4 or not 1 <= data[2] <= 4
            or not 1 <= data[3] <= 9 or data[4] or max(data[5:8]) > 1
            or data[8:13] != bytes([0, 1, 0, 0, 0]) or 128 in data[13:-1:4]):
        raise ValueError("expected a single-player DOOM 1.9 demo up to 128 KiB")
    return [data[2], data[3], data[1] + 1, 0]


def export_demo(disk, output):
    """Export the guest's bytes only after validating a complete recording."""
    tree = mkimage.read_tree(disk.read_bytes())
    try:
        entry = tree["data"][1]["apps"][1]["doom"][1]["record.lmp"]
    except KeyError:
        raise ValueError("no recording on disk, finish with Q or quit from the game menu") from None
    data = entry[1]
    if entry[0] != "file" or len(data) % 6 or len(data) > 131072 * 6:
        raise ValueError("invalid recording size")
    demo = bytes(mkimage._word_at(data, i) for i in range(len(data) // 6))
    demo_start(demo)
    with output.open("xb") as target:
        target.write(demo)
    print(f"Recorded {output} ({(len(demo) - 14) // 4} tics)", flush=True)


def validate_game(wad, start=None):
    """Explain common data mistakes before opening a desktop with no terminal."""
    if len(wad) < 12 or wad[:4] != b"IWAD":
        raise ValueError("choose a complete DOOM IWAD, such as DOOM.WAD")
    count, offset = struct.unpack_from("<II", wad, 4)
    if not 1 <= count <= 8192 or offset + 16 * count > len(wad):
        raise ValueError("the IWAD directory is incomplete or too large for T27")
    entries = {}
    for pos, size, name in struct.iter_unpack("<II8s", wad[offset:offset + 16 * count]):
        if pos + size > len(wad):
            raise ValueError("the IWAD contains data outside the file")
        entries[name.rstrip(b"\0")] = pos, size
    if b"E1M1" not in entries:
        raise ValueError("choose an episode-based DOOM IWAD containing E1M1")
    if start and start[0]:
        level = f"E{start[0]}M{start[1]}"
        if level.encode() not in entries:
            raise ValueError(f"{level} is absent from this IWAD")
    for name, minimum in [(b"PLAYPAL", 768), (b"TITLEPIC", 1288),
                          (b"PNAMES", 4), (b"TEXTURE1", 4)]:
        if entries.get(name, (0, 0))[1] < minimum:
            raise ValueError(f"the IWAD has missing or incomplete {name.decode()} data")
    if struct.unpack_from("<HH", wad, entries[b"TITLEPIC"][0]) != (320, 200):
        raise ValueError("the IWAD needs a 320 by 200 title picture")
    return entries


def read_demo(path, wad):
    if re.fullmatch(r"DEMO[1-4]", str(path), re.I) and not path.is_file():
        name = str(path).upper().encode()
        entries = validate_game(wad)
        if name not in entries:
            raise ValueError(f"{path} is absent from this IWAD")
        pos, size = entries[name]
        data = wad[pos:pos + size]
    else:
        with path.open("rb") as stream:
            data = stream.read(131073)
    return data, demo_start(data)


def pack(data):
    """Encode groups of five octets directly as three balanced trytes."""
    length = len(data)
    out = bytearray(6 + (length + 4) // 5 * 6)
    out[:6] = mkimage._words([length])
    radix = 3 ** mkimage.isa.TRITS_PER_TRYTE
    half = radix // 2
    # Adding half a radix before each division yields balanced remainders.
    write = struct.Struct("<hhh").pack_into
    pos = 6
    if length % 5:
        data = data + bytes(5 - length % 5)
    for low, high in struct.iter_unpack("<IB", data):
        rest, a = divmod(low + (high << 32) + half, radix)
        c, b = divmod(rest + half, radix)
        write(out, pos, a - half, b - half, c)
        pos += 6
    return bytes(out)


def text_entry(value):
    return ("file", mkimage._words([ord(c) for c in value]), False)


def compile_programs(sources, incremental):
    """Reuse unchanged executables on play launches. Verification always recompiles."""
    if not incremental:
        return [do.build_texe(path)[1] for path in sources]
    manifest = do.BUILD / "doom-programs.json"
    try:
        previous = json.loads(manifest.read_bytes())
        if not isinstance(previous, dict):
            previous = {}
    except (OSError, ValueError):
        previous = {}
    tools = ROOT / "tools"
    compiler = [ROOT / "do.py", *sorted((tools / "tas").rglob("*.py")),
                *sorted((tools / "tcomp").rglob("*.py"))]
    hashes = {}

    def fingerprint(path):
        if path not in hashes:
            hashes[path] = do._digest([path.as_posix().encode(), path.read_bytes()]).encode()
        return hashes[path]

    common = do._digest(map(fingerprint, compiler)).encode()
    current = {}
    executables = []
    for source in sources:
        name, inputs = do.program_sources(source)
        key = do._digest([common, *map(fingerprint, inputs)])
        path = do.BUILD / f"{name}.texe"
        data = path.read_bytes() if path.is_file() else None
        if data is None or previous.get(name) != [key, do._digest([data])]:
            data = do.build_texe(source)[1]
        current[name] = [key, do._digest([data])]
        executables.append(data)
    do._replace(manifest, json.dumps(current).encode())
    return executables


def episode_text(header):
    """Read the optional local English strings without invoking a C compiler."""
    if not header.is_file():
        return {}
    lines = header.read_text(encoding="latin1").replace("\\\n", "").splitlines()
    stories = {}
    titles = [""] * 36
    for line in lines:
        title = re.fullmatch(r'#define\s+HUSTR_E([1-4])M([1-9])\s+"([ -~]{1,47})"\s*', line)
        if title and title[3].startswith(f"E{title[1]}M{title[2]}: "):
            titles[(int(title[1]) - 1) * 9 + int(title[2]) - 1] = title[3]
        match = re.fullmatch(r'#define\s+E([1-4])TEXT\s+((?:\s*"(?:[^"\\]|\\.)*")+\s*)', line)
        if match:
            parts = re.findall(r'"(?:[^"\\]|\\.)*"', match[2])
            story = "".join(json.loads(part) for part in parts)
            if 0 < len(story) < 1024 and all(c == "\n" or " " <= c <= "~" for c in story):
                stories["doom.e" + match[1]] = text_entry(story)
    if any(titles):
        stories["doom.map"] = text_entry("".join(title.ljust(48, "\0") for title in titles))
    return stories


def movement_table():
    """Generate fine sine and slope-to-angle samples for movement and wall slides."""
    single = struct.Struct("<f")
    def sample(index):
        # tables.c uses the midpoint of each interval and single-precision angles.
        radians = single.unpack(single.pack((index + 0.5) * 3.141592657 / 4096))[0]
        return int(65536 * math.sin(radians))

    # Include the extra quarter turn for cosine.
    sine = [sample(i) for i in range(10240)]
    angles = [int(single.unpack(single.pack(math.atan(i / 2048) * 2147483648 / 3.141592657))[0])
              for i in range(2049)]
    return ("file", mkimage._words(sine + angles), False)


def random_table(source):
    """Extract the 256 gameplay bytes when the local reference is present."""
    if source.is_file():
        match = re.search(r'\brndtable\s*\[256\]\s*=\s*\{([\d,\s]+)\}', source.read_text())
        if match:
            values = [int(n) for n in re.findall(r'\d+', match[1])]
            if len(values) == 256 and max(values) < 256:
                return {"doom.rnd": ("file", mkimage._words(values), False)}
    return {}


def build(wad, *, desktop=False, audio=False, filename="doom.timg", incremental=False, previous=None, start=None, demo=None, record=False):
    do.BUILD.mkdir(parents=True, exist_ok=True)
    rom = do.build_rom()
    commands = ["user/sh"]
    wanted = {"screen", "ui.font"}
    if desktop:
        commands += ["user/session", "user/runapp", "user/term",
                     "app/panel", "app/launcher", "app/settings", "app/files", "user/docopen", "app/share"]
        wanted.update(("launcher.app", "term.app", "panel.app", "settings.app",
                       "term.desktop", "settings.desktop", "files.app", "files.desktop", "openwith",
                       "share.desktop", "share.app"))
    sources = ["sw/kernel", *("sw/" + source for source in commands), "sw/optional/doom"]
    kernel, *binaries, game = compile_programs(sources, incremental)
    programs = [(source.split("/")[1], data) for source, data in zip(commands, binaries, strict=True)]
    files = [(name, data) for name, data in do.system_files() if name in wanted]
    tree = mkimage._system_tree(programs, files, {})
    apps = tree[mkimage.ADDED][1]
    apps["doom"] = ("file", mkimage._sectored(game), True)
    apps["doom.wad"] = ("file", pack(wad), False)
    apps["doom.sin"] = movement_table()
    apps.update(episode_text(ROOT / "_local/linuxdoom-1.10/d_englsh.h"))
    apps.update(random_table(ROOT / "_local/linuxdoom-1.10/m_random.c"))
    if demo is not None:
        apps["doom.lmp"] = ("file", mkimage._words([len(demo), *demo]), False)
    if desktop:
        if record:
            apps["doom.rec"] = text_entry("1")
        if start and demo is None:
            apps["doom.start"] = ("file", mkimage._words(start), False)
        apps["doom.desktop"] = text_entry("DOOM\nPlay the four classic episodes\n")
        access = "network" if audio else "offline"
        apps["doom.app"] = text_entry(f"app 1 {access} 4096 9 6 private restricted\n")
        # Restore a normal managed application on the dedicated disk.
        workspace = "0 0 0 0 0 0 runapp /apps/doom\n"
        tree["settings"] = ("dir", {"workspace": text_entry(workspace)})
    if previous is not None and previous.exists():
        restore_data(tree, previous)
    disk = do.BUILD / filename
    disk.write_bytes(mkimage.build_tree(kernel, tree))
    return rom, disk


def play_disk(wad):
    """Keep play sessions isolated from verification builds and other WADs."""
    return ROOT / "_local" / "doom-saves" / (hashlib.sha256(wad).hexdigest() + ".timg")


def carry_save(disk, previous):
    """Carry the guest checkpoint and control bindings onto the fresh disk."""
    if not previous.exists():
        return
    reader = mkimage._Reader(disk.read_bytes())
    tree = reader.tree()
    restore_data(tree, previous)
    disk.write_bytes(mkimage.build_tree(reader.kernel(), tree))


def restore_data(tree, previous):
    old = mkimage.read_tree(previous.read_bytes())

    def storage(root):
        if "session" not in root[mkimage.SYSTEM][1]:
            return root[mkimage.ADDED][1]
        for folder in ("data", "apps", "doom"):
            entry = root.setdefault(folder, ("dir", {}))
            if entry[0] != "dir":
                raise mkimage.ImageError("invalid game storage")
            root = entry[1]
        return root

    source = storage(old)
    target = storage(tree)
    files = [("doom.sav", 600000), ("doom.cfg", 60), ("options.cfg", 48)]
    files.extend((f"doom{i}.sav", 600000) for i in range(2, 7))
    for name, limit in files:
        if name in source:
            entry = source[name]
            if entry[0] != "file" or entry[2] or len(entry[1]) > limit:
                raise mkimage.ImageError(f"invalid {name} entry")
            target[name] = entry


def check_ok(output):
    return (b"WAD check passed" in output.splitlines()
            and b"bye" in output.splitlines()
            and b"died:" not in output and b"[-1]" not in output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wad", nargs="?", type=Path, default=ROOT / "_local/DOOM.WAD")
    parser.add_argument("--map", type=str.upper, help="open the developer viewer at a map such as E1M1")
    start_mode = parser.add_mutually_exclusive_group()
    start_mode.add_argument("-warp", nargs=2, type=int, metavar=("EPISODE", "MAP"))
    start_mode.add_argument("-episode", type=int, choices=range(1, 5))
    start_mode.add_argument("-playdemo", type=Path, metavar="FILE", help="play a single-player 1.9 .lmp")
    start_mode.add_argument("-timedemo", type=Path, metavar="DEMO",
                            help="benchmark a .lmp or DEMO1 through DEMO4 without opening the desktop")
    start_mode.add_argument("-loadgame", type=int, choices=range(6), help="load a slot numbered 0 through 5")
    parser.add_argument("-skill", type=int, choices=range(1, 6), help="start at skill 1 through 5")
    parser.add_argument("-record", type=Path, metavar="FILE", help="record one level to a new 1.9 .lmp file")
    parser.add_argument("-fast", action="store_true", help="use fast monsters")
    parser.add_argument("-respawn", action="store_true", help="respawn dead monsters")
    parser.add_argument("-nomonsters", action="store_true", help="omit monsters at level start")
    parser.add_argument("--music", action="store_true", help="enable music through the Windows MIDI device")
    parser.add_argument("--sound", action="store_true", help="play WAD effects via Windows loopback audio")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--build-only", action="store_true")
    mode.add_argument("--check", action="store_true", help="inspect all maps in the guest")
    args = parser.parse_args()
    if args.map is not None and not re.fullmatch(r"E[1-9]M[1-9]", args.map):
        parser.error("expected a map name such as E1M1")
    start = None
    playback = args.playdemo or args.timedemo
    if args.timedemo and (args.sound or args.music):
        parser.error("-timedemo runs without audio")
    if args.record:
        if playback or args.loadgame is not None or args.check or args.map:
            parser.error("-record requires a fresh single-player level")
        if args.record.exists() or not args.record.parent.is_dir():
            parser.error("-record requires a new file in an existing directory")
    if playback and (args.skill or args.fast or args.respawn or args.nomonsters or args.map or args.check):
        parser.error("demo playback uses the skill, level and monster settings recorded in the demo")
    if args.loadgame is not None:
        if args.skill:
            parser.error("-loadgame restores the saved skill")
        start = [0, 0, 0, args.loadgame + 1]
    elif args.warp or args.episode or args.skill or args.record:
        episode, level = args.warp or (args.episode or 1, 1)
        if not 1 <= episode <= 4 or not 1 <= level <= 9:
            parser.error("-warp expects episode 1..4 and map 1..9")
        start = [episode, level, args.skill or 3, 0]
    if args.fast or args.respawn or args.nomonsters:
        start = (start or [0, 0, 0, 0]) + [int(args.fast), int(args.respawn), int(args.nomonsters)]
    if start and (args.map or args.check):
        parser.error("game start options require the player app")
    do.require_conda_env()
    if not do.build_tag:
        do.BUILD = ROOT / "build" / "doom"
    if not args.wad.is_file():
        parser.error(f"provide an IWAD file (missing {args.wad})")
    if args.wad.stat().st_size > 60_000_000:
        parser.error("IWAD exceeds the optional disk budget")
    try:
        wad = args.wad.read_bytes()
        desktop = not args.check and not args.timedemo and args.map is None
        demo = None
        if playback:
            demo, start = read_demo(playback, wad)
        if desktop or args.timedemo:
            validate_game(wad, start)
        previous = None
        if not args.check and not args.build_only and not args.timedemo:
            previous = play_disk(wad)
            previous.parent.mkdir(parents=True, exist_ok=True)
        rom, disk = build(wad, desktop=desktop, audio=args.sound or args.music,
                          incremental=not args.check, previous=previous, start=start, demo=demo, record=bool(args.record))
    except (mkimage.ImageError, OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Local disk {disk}", flush=True)
    if args.build_only:
        return 0
    do.cargo_build_fast()
    flags = ["--rom", str(rom), "--disk", str(disk)]
    if args.timedemo:
        before = time.perf_counter()
        run = subprocess.run([str(do.FAST_CLI), *flags, "--max-steps", "1000000000000"],
                             input=b" doom timedemo\n exit\n", stdout=subprocess.PIPE)
        elapsed = time.perf_counter() - before
        sys.stdout.buffer.write(run.stdout)
        match = re.search(rb"timedemo (\d+) frames,", run.stdout)
        if run.returncode or not match or b"died:" in run.stdout or b"bye" not in run.stdout.splitlines():
            return run.returncode or 1
        frames = int(match[1])
        print(f"{frames}/{(len(demo) - 14) // 4} commands in {elapsed:.3f}s "
              f"({frames / elapsed:.2f} fps including guest boot and level load)")
        return 0
    if args.check:
        run = subprocess.run([str(do.FAST_CLI), *flags, "--max-steps", "1000000000", "--stats"],
                             input=b" doom check\n exit\n", stdout=subprocess.PIPE)
        sys.stdout.buffer.write(run.stdout)
        return run.returncode or int(not check_ok(run.stdout))
    if args.map:
        print("Developer viewer. F freezes enemies, Esc exits.", flush=True)
    else:
        print("Choose New game or Continue. Esc opens the pause menu.", flush=True)
    flags.extend(["--disk-out", str(previous), "--time", "now"])
    import doom_sound
    import doom_midi
    try:
        with doom_midi.output() if args.music else nullcontext(None) as midi:
            audio = doom_sound.player(wad, midi=midi, enable_effects=args.sound) if args.sound or midi else nullcontext(0)
            with audio as port:
                mode = "both" if args.sound else "music"
                if not midi:
                    mode = "effects"
                command = f"doom {args.map or 'play'} persist {port} {mode}\n"
                if desktop:
                    if port:
                        config = mkimage._words([port, int(args.sound), int(args.music)])
                        disk.write_bytes(mkimage.install(disk.read_bytes(), "doom.audio", config, False))
                    command = ""
                status = subprocess.run([str(do.FAST_GUI), *flags], input=command.encode()).returncode
                if args.record and status == 0:
                    export_demo(previous, args.record)
                return status
    except (ImportError, OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
