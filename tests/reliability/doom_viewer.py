"""Optional tests with a local classic episode IWAD. No assets in Git."""
import argparse
from pathlib import Path
import re
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do

do.tas_module()
import doom
import mkimage


def reference(raw):
    """Independently follow each player start through the on-disk tree."""
    magic, count, offset = struct.unpack_from("<4sII", raw)
    assert magic == b"IWAD"
    entries = list(struct.iter_unpack("<II8s", raw[offset:offset + count * 16]))
    for base, (_, _, name) in enumerate(entries):
        if not re.fullmatch(rb"E[1-9]M[1-9]", name.rstrip(b"\0")):
            continue

        def section(index, record):
            pos, length, _ = entries[base + index]
            return list(struct.iter_unpack("<" + record, raw[pos:pos + length]))

        x, y, angle, _, _ = next(t for t in section(1, "hhhHH") if t[3] == 1)
        lines = section(2, "10xHH")
        nodes = section(7, "hhhh16xHH")
        node = len(nodes) - 1
        while node < 32768:
            ox, oy, dx, dy, right, left = nodes[node]
            child = left if dx * (y - oy) > dy * (x - ox) else right
            assert child < node or child >= 32768
            node = child
        _, first = section(6, "HH")[node - 32768]
        line, side = section(5, "6xHH2x")[first]
        sector, = section(3, "28xH")[lines[line][side]]
        yield (name[:4].decode(), len(section(4, "hh")), len(lines), x, y, angle, sector)


def guest(rom, disk):
    result = subprocess.run([str(do.FAST_CLI), "--rom", str(rom), "--disk", str(disk),
                             "--max-steps", "1000000000"], capture_output=True,
                            input=b" doom check\n exit\n", timeout=180, check=True)
    return result.stdout


def check_errors(rom, disk, raw):
    # Exercise errors in the guest instead of rejecting them in the packer.
    image = disk.read_bytes()
    broken = disk.with_name("invalid.timg")
    offset = struct.unpack_from("<I", raw, 8)[0]
    index = next(i for i, (_, _, name) in enumerate(struct.iter_unpack(
        "<II8s", raw[offset:offset + struct.unpack_from("<I", raw, 4)[0] * 16]))
                 if name.rstrip(b"\0") == b"LINEDEFS")
    line = struct.unpack_from("<I", raw, offset + 16 * index)[0]
    for at, replacement, error in [
        (0, b"FAIL", b"expected IWAD"),
        (offset, b"\xff" * 4, b"entry outside IWAD"),
        (line, b"\xff\xff", b"bad vertex reference"),
    ]:
        data = bytearray(raw)
        data[at:at + len(replacement)] = replacement
        broken.write_bytes(mkimage.install(image, "doom.wad", doom.pack(data), False))
        output = guest(rom, broken)
        assert error in output and b"died:" not in output and not doom.check_ok(output), output
        print("ok", error.decode(), flush=True)


def screenshot(rom, disk, palette, name, keys="", label=None, frames=650, *, freeze=True, destination=None):
    from PIL import Image
    from tfont.reader import read
    shot = do.BUILD / f"{label or name}.ppm"
    command = [str(do.FAST_GUI), "--rom", str(rom), "--disk", str(disk), "--mouse", "",
               "--frames", str(frames), "--screenshot", str(shot), "--stats"]
    sequence = f"doom {name}\n" + "\0" * 200 + ("f" if freeze else "") + keys
    result = subprocess.run(command, input=sequence.encode(),
                            capture_output=True, timeout=180, check=True)
    (shot.with_suffix(".log")).write_bytes(result.stderr)
    font = ROOT / "sw/font/screen.tfont"
    assert read(shot, font, at=(60, 90), size=(4, 1)) == [destination or name], shot
    with Image.open(shot) as frame:
        scene = frame.crop((52, 114, 692, 514))
        # Some dark starts face a switch with very few colours. Require
        # nonuniform content drawn exclusively from this IWAD's palette.
        colours = {rgb for _, rgb in scene.getcolors(640 * 400)}
        assert len(colours) > 1 and colours <= palette, (shot, colours - palette)
        print("ok", shot.stem, len(colours), "colours", flush=True)
        return scene.tobytes()


def replay(route):
    """Leave a frame between input batches and allow each shot to recover."""
    keys = "\0".join(route[i:i + 12] for i in range(0, len(route), 12))
    return keys.replace("j", "j" + "\0" * 120)


def check_teleport(rom, disk, palette, raw):
    """Compare the first E2M1 jump with spawning at its destination."""
    landed = screenshot(rom, disk, palette, "E2M1", replay("w" * 17 + "aaaaww"),
                        "landed", frames=1100)
    _, count, directory = struct.unpack_from("<4sII", raw)
    entries = list(struct.iter_unpack("<II8s", raw[directory:directory + count * 16]))
    base = next(i for i, (_, _, n) in enumerate(entries) if n.rstrip(b"\0") == b"E2M1")
    p, size, name = entries[base + 1]
    assert name.rstrip(b"\0") == b"THINGS"
    starts = range(p, p + size, 10)
    player = next(i for i in starts if struct.unpack_from("<H", raw, i + 6)[0] == 1)
    assert any(struct.unpack_from("<hhhH", raw, i) == (1696, 352, 315, 14) for i in starts)
    data = bytearray(raw)
    struct.pack_into("<hhh", data, player, 1696, 352, 315)
    fixture = disk.with_name("teleport.timg")
    fixture.write_bytes(mkimage.install(disk.read_bytes(), "doom.wad", doom.pack(data), False))
    # Reload after F so enemies facing the new start cannot turn toward
    # the player during the initial wait for the window to open.
    expected = screenshot(rom, fixture, palette, "E2M1", "[]", "destination", frames=1100)
    assert landed == expected, "wrong landing"


def check_nuclear_plant(rom, disk, palette):
    """Collect the red card, use the lock and fight through both ambushes."""
    from tfont.reader import read

    east = ("w" * 6 + "dddd" + "w" * 26 + " wwwwwddddwaaaawwwwwddddwwaaaa"
            + "w" * 10 + "aaaa" + "w" * 16 + "aaaa" + "w" * 9)
    lock = ("s" * 9 + "dddd" + "s" * 16 + "dddd" + "s" * 10 + "aaaawwaaaawwwwwdddd"
            + "waaaa" + "w" * 42 + "dddd" + "w" * 13 + "aaaa" + "w" * 9 + " ")
    lift = ("w" * 10 + "ddddwwwwwaaaa" + "w" * 23 + "dddd" + "w" * 14
            + "ddddwwwwwwaaaa" + "w" * 27)
    # Shoot the former human and imp, use the switch, follow the narrow
    # passage, then open the exit door and shoot the last imp.
    passage = ("j" * 8 + "wwwwwww ddddwwwwaaaawddddwaaaawddddwaaaawwww"
               + "ddddwwwddddwaaaa" + "w" * 10 + "aaaawddddwwwwwwaaaawwddddww ")
    route = east + lock + lift + passage + "wwwww" + "j" * 6 + "wwwwwww "
    arrival = screenshot(rom, disk, palette, "E1M2", replay(route), "plant", frames=4800,
                         destination="E1M3")
    status, = read(do.BUILD / "plant.ppm", ROOT / "sw/font/screen.tfont", at=(60, 520), size=(51, 1))
    assert status.rstrip() == "HP101 AR000 B061 S020 R000 C000 ------ ------", status
    assert arrival == screenshot(rom, disk, palette, "E1M3", label="refinery"), "wrong E1M3 spawn"


def check_progression(rom, disk, palette):
    """Walk the original E1M1, passing the imp with enemies frozen."""
    from tfont.reader import read

    # Approach the first door, cross the zigzag bridge, skirt the barrel
    # and imp, then turn west in the exit room and use the switch.
    route = ("w" * 20 + "dddd" + "w" * 7 + "aaaa" + "w" * 14 + "ddddwwwwww "
             + "w" * 17 + "ddddwwwwaaaa" + "w" * 17 + "ddwwwwwaa" + "w" * 9
             + "dddd" + "w" * 38 + " wwwwwwwaaaawwwdddd" + "w" * 10
             + "ddddwwaaaawww wwwwwddddww ")

    keys = replay(route)
    arrival = screenshot(rom, disk, palette, "E1M1", keys, "exit", frames=2200, destination="E1M2")
    status, = read(do.BUILD / "exit.ppm", ROOT / "sw/font/screen.tfont", at=(60, 520), size=(51, 1))
    assert "HP101" in status and "B050" in status, status
    assert arrival == screenshot(rom, disk, palette, "E1M2", label="fresh"), "wrong spawn after exit"

    # The switch behind the pillar opens a remote passage. The only
    # visible change at this angle should be its pressed texture.
    pillar = "w" * 12 + "aaaa" + "w" * 21 + "ddddwwwwwwaaaawwwaaaa"
    before = screenshot(rom, disk, palette, "E1M1", replay(pillar), "switch", frames=1200)
    after = screenshot(rom, disk, palette, "E1M1", replay(pillar + " "), "pressed", frames=1200)
    assert before != after, "switch did not change texture"


def check_pistol(rom, disk, palette):
    """Classic E2M5 starts facing a manual door and a shotgunner."""
    from tfont.reader import read

    def fire(label, keys, bullets, result):
        scene = screenshot(rom, disk, palette, "E2M5", keys, label, frames=1300)
        status, = read(do.BUILD / f"{label}.ppm", ROOT / "sw/font/screen.tfont",
                       at=(60, 520), size=(51, 1))
        assert f"B{bullets:03}" in status and status.rstrip().endswith(result), status
        return scene

    # Frozen scenery and a recovered weapon should reproduce the exact
    # same pixels after a nonlethal shot, including any occluded areas.
    closed = screenshot(rom, disk, palette, "E2M5", label="closed")
    assert fire("blocked", "j", 49, "MISS") == closed
    opened = screenshot(rom, disk, palette, "E2M5", "ww ", "open")
    assert fire("hit", "ww j", 49, "HIT") == opened
    shots = ("\0" * 250).join(["j"] * 3)
    assert fire("kill", "ww " + shots, 47, "KILL") != opened
    print("ok E2M5 blocked shot, hit, recovery, ammo and death", flush=True)


def check_enemies(rom, disk, palette):
    """Stand in the E2M5 doorway, then restart after the fatal attack."""
    from tfont.reader import read

    def encounter(label, keys, frames):
        scene = screenshot(rom, disk, palette, "E2M5", keys, label, frames, freeze=False)
        status, = read(do.BUILD / f"{label}.ppm", ROOT / "sw/font/screen.tfont",
                       at=(60, 520), size=(51, 1))
        return scene, status

    start, initial = encounter("safe", "i", 650)
    assert initial.startswith("HP100 AR000 B050"), initial
    _, damage = encounter("injured", "ww ", 610)
    assert re.match(r"HP0[1-9]0 AR000 B050", damage), damage
    _, dead = encounter("dead", "ww ", 2000)
    assert dead.startswith("HP000") and "R Restart map" in dead, dead
    # Death locks movement and firing. Restart must restore the closed
    # door, player start, pistol, inventory and health.
    restored, status = encounter("restart", "ww " + "\0" * 1800 + "wjri", 2350)
    assert restored == start and status == initial, status
    print("ok E2M5 damage, death and restart", flush=True)


def check_weapons(rom, disk, palette, raw):
    """Collect the E2M5 shotgun, then check other weapons on a private fixture."""
    from tfont.reader import read
    font = ROOT / "sw/font/screen.tfont"

    def exercise(image, label, keys, weapon, ammo, outcome):
        frame = screenshot(rom, image, palette, "E2M5", "ww " + keys, label, frames=1250)
        shot = do.BUILD / f"{label}.ppm"
        assert read(shot, font, at=(128, 90), size=(len(weapon), 1)) == [weapon], label
        status, = read(shot, font, at=(60, 520), size=(51, 1))
        assert ammo in status and status.rstrip().endswith(outcome), (label, status)
        return frame

    take = ("j" + "\0" * 120) * 3 + "wwwwww3"
    ready = exercise(disk, "pickup", take, "3 Shotgun", "B047 S004", "-3----")
    pumped = exercise(disk, "pump", take + "j", "3 Shotgun", "B047 S003", "MISS")
    assert ready == pumped, "pump left stale pixels"

    # Replace unused multiplayer starts in a copy. The original file and
    # the normal test disk remain intact. The guest still picks everything up.
    _, count, offset = struct.unpack_from("<4sII", raw)
    entries = list(struct.iter_unpack("<II8s", raw[offset:offset + count * 16]))
    base = next(i for i, (_, _, n) in enumerate(entries) if n.rstrip(b"\0") == b"E2M5")
    p, size, name = entries[base + 1]
    assert name.rstrip(b"\0") == b"THINGS"
    places = [i for i in range(p, p + size, 10)
              if struct.unpack_from("<H", raw, i + 6)[0] in (2, 3, 4, 11)]
    assert len(places) >= 5
    data = bytearray(raw)
    for i, kind in zip(places, (2002, 2003, 2004, 2005, 2006)):
        struct.pack_into("<hhhHH", data, i, -1536, 2360, 0, kind, 7)
    fixture = disk.with_name("weapons.timg")
    fixture.write_bytes(mkimage.install(disk.read_bytes(), "doom.wad", doom.pack(data), False))
    for case in [
        ("punch", "11j", "1 Fists", "B070", "MISS"),
        ("chainsaw", "wwww1j", "1 Chainsaw", "B070", "KILL"),
        ("burst", "4j", "4 Chaingun", "B068", "HIT"),
        ("rocket", "5j", "5 Rockets", "R001", "KILL"),
        ("plasma", "6j", "6 Plasma", "C079", "HIT"),
        ("bfg", "7j", "7 BFG", "C040", "KILL"),
    ]:
        exercise(fixture, *case)
    print("ok E2M5 drops, selection, pump recovery, bursts, melee and projectiles", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wad", type=Path, nargs="?", default=ROOT / "_local/DOOM.WAD")
    parser.add_argument("--screens", action="store_true")
    parser.add_argument("--pistol", action="store_true", help="test the classic E2M5 doorway encounter")
    parser.add_argument("--enemies", action="store_true", help="test E2M5 damage, death and restart")
    parser.add_argument("--weapons", action="store_true", help="test drops and weapon selection on E2M5")
    parser.add_argument("--progression", action="store_true", help="walk E1M1 and exit into E1M2")
    parser.add_argument("--plant", action="store_true", help="walk E1M2 and exit into E1M3")
    parser.add_argument("--teleport", action="store_true", help="compare E2M1 teleport with its destination")
    args = parser.parse_args()
    do.require_conda_env()
    if not do.build_tag:
        do.BUILD = ROOT / "build/doom-test"
    do.cargo_build_fast()
    raw = args.wad.read_bytes()
    rom, disk = doom.build(raw)
    expected = list(reference(raw))
    output = guest(rom, disk)
    (do.BUILD / "check.log").write_bytes(output)
    rows = [line for line in output.decode().splitlines() if re.match(r"^E\dM\d ", line)]
    assert doom.check_ok(output) and rows == [" ".join(map(str, row)) for row in expected], output
    print("ok", len(rows), "maps and starting sectors", flush=True)
    check_errors(rom, disk, raw)
    if args.screens or args.pistol or args.enemies or args.weapons or args.progression or args.plant or args.teleport:
        _, count, offset = struct.unpack_from("<4sII", raw)
        lumps = {n.rstrip(b"\0"): p for p, _, n in struct.iter_unpack(
            "<II8s", raw[offset:offset + count * 16])}
        p = lumps[b"PLAYPAL"]
        palette = set(struct.iter_unpack("BBB", raw[p:p + 768]))
        if args.teleport:
            check_teleport(rom, disk, palette, raw)
        if args.plant:
            check_nuclear_plant(rom, disk, palette)
        if args.progression:
            check_progression(rom, disk, palette)
        if args.weapons:
            check_weapons(rom, disk, palette, raw)
        if args.enemies:
            check_enemies(rom, disk, palette)
        if args.pistol:
            check_pistol(rom, disk, palette)
    if args.screens:
        start = expected[0][0]
        original = screenshot(rom, disk, palette, start)
        for name, *_ in expected[1:]:
            screenshot(rom, disk, palette, name)
        assert original == screenshot(rom, disk, palette, start, "d0", "reset")
        assert original != screenshot(rom, disk, palette, start, "d", "turn")
        screenshot(rom, disk, palette, start, "p", "palette")
        screenshot(rom, disk, palette, start, "t", "title")


if __name__ == "__main__":
    main()
