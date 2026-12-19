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
                            capture_output=True, timeout=max(180, frames // 20), check=True)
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


def refinery_keys(secret):
    """Repeat a key by its count. A space uses a switch and a dot waits."""
    west = ("4w 4w4a14w4d15w4d2w4a2j4aw4d2w "
            "5w4dw4a9w4dw4a6j4a2w4d")
    if secret:
        # Open the northwest passage and run over the timed platform.
        approach = ("3w4a8w4a5w4a6w4a2w 2s4d6s4d5s4d8s4a12w4d7w"
                    "2d16w2d7w4d3w4a5w4dw4a4w2a4w2a2w2d3w2aw2d10w")
        # Raise the bridge, ride the lift, then circle back to the start.
        bridge = ("2d5w4d3j7ws4d4w4aw4dw4a8w4a4w 4s4d 9w4d12w.."
                  "7w4d2w4a11w4a10w4d12w4d1w4a6w4d1w4a15w4a13w4a")
        exit_room = "40w3j5w4d5w4a3w4a3w4d6j4w4d8w4dw4a2w 4w4d2w "
        path = west + approach + bridge + exit_room
    else:
        # Raise the island, collect the blue card and retrace the west hall.
        card = ("14w 4w4d2w4a23w4d14w .16w3j8w4a4w4d5w4a3j4dw4a2j9w4d8w4d15w"
                "15s4a8s4a9s4d6s4a4s4d38s4a23s4d2s4a15s4dw4a12s4aw4d7s4aw4d15s")
        # Unlock the east door and wait for the ten stairs to rise.
        stairs = ("4d26w4a18w4a3w4d3w 7w4d15w4a6j10w3j5w4d4w4a2w4d7w4a2w3dwd"
                  "8w.11w6j12w 5w4d4w ")
        path = west + card + stairs
    return route_keys(path, secret)


def route_keys(path, secret=False):
    path = re.sub(r"(\d+)([wasdj])", lambda m: m[2] * int(m[1]), path)
    # Give the desktop time to drain its key queue between batches.
    # Keep the run across the northwest platform uninterrupted.
    cuts = ([0, 48, 96, 144, 192, 220, 310, 360, 404, 452, 500, 548, 596]
            if secret else list(range(0, len(path), 48)))
    keys = ("\0" * 120).join(path[a:b] for a, b in zip(cuts, cuts[1:] + [len(path)]))
    return keys.replace("j", "\0" * 45 + "j" + "\0" * 120).replace(".", "\0" * 360)


def check_route(rom, disk, palette, start, path, label, frames, destination, stats):
    from tfont.reader import read

    screenshot(rom, disk, palette, start, route_keys(path), label,
               frames=frames, destination=destination)
    status, = read(do.BUILD / f"{label}.ppm", ROOT / "sw/font/screen.tfont",
                   at=(60, 520), size=(51, 1))
    assert status.rstrip() == stats, status


def check_refinery(rom, disk, palette):
    from tfont.reader import read

    for secret, label, destination, frames, stats in [
        (False, "stairs", "E1M4", 11200, "HP102 AR004 B029 S004"),
        (True, "bridge", "E1M9", 8600, "HP107 AR001 B080 S032"),
    ]:
        screenshot(rom, disk, palette, "E1M3", refinery_keys(secret), label,
                   frames=frames, destination=destination)
        status, = read(do.BUILD / f"{label}.ppm", ROOT / "sw/font/screen.tfont",
                       at=(60, 520), size=(51, 1))
        assert status.rstrip() == stats + " R000 C000 ------ -3----", status


def check_command(rom, disk, palette):
    path = (
        # Open the first door and pick up blue.
        "4w 15w2d10w2d4w2a12w2a18w2a9w2a8w2dw2a13w2a3w"
        # Cross the southwest lock and turn north for yellow.
        "4d7w2d19w2a4w2a22w2d3w w2d5w2d6w2d24w2d5w2a4w4a5w2d5w2d8w2dw"
        # Raise the crossing, unlock the yellow door and use the exit.
        "4a6w4d3w2d7w4a 4dw2aw w2aw2d8w2d5w4a2w4a18w2d2w2a3w 5w "
    )
    check_route(rom, disk, palette, "E1M4", path, "command", 3200, "E1M5",
                "HP104 AR000 B060 S004 R000 C000 ------ ------")


def check_military(rom, disk, palette):
    path = (
        # Get yellow in the west and red behind the east lock.
        "8w4a9w2a4w2a17w2d4w2a6w4a9w4a10w2a8w2d12w2d14w"
        "2d15w2a8w2a2w2d7w2a9w 13w2dw2aw"
        # Unlock the west switch and expose the blue key.
        "8a10w2dw2a16w2a4w2d12w2d4w2a12w 12w2a3w2d6w4a5w2a2w2d "
        # Clear the middle pair of demons and head through the blue door.
        "6d2w2d5w4d6w2a3w2d28w2d5w2aw4a30j5w17w4aw4d9w2a"
        "4w2d13w2d8w2a9w 3w2a2w"
        # Drop down, clear the switch and raise the bridge.
        "10w2a7w4d7w2d3w2d2w4d"
        # Call the lift, ride back up and cross to the exit.
        "6jw 6d2w4a9w2a9w2aw2a2w 3w..w w2a2w2d6w4a7w2a5w2a "
    )
    check_route(rom, disk, palette, "E1M9", path, "military", 11500, "E1M4",
                "HP100 AR001 B014 S000 R000 C000 ------ ------")


def check_lab(rom, disk, palette):
    path = (
        # Trigger the eastern bridge and clear the yellow card room.
        "18w2d7w2d15w2a3w2d11w2a2w2aws2d8a4w2d11w2aw2d5w2d3w"
        "2d7w2d4w2d2w6j4w2a5w2d6w2a6w2d3w2a2w2a2w4a12j9w2a4w"
        # Unlock the west lift and go around the pit to the switch.
        "8a4w2d8w4d4w4d5w2a7w2d6w2a4w2d5w2a6w2a6w2d2w4d8w2d"
        " 2w2a16w2dw4a4w 9w4a2w2d11w2d12w2d4w4d12w2d7w "
        # Return to the lift and ride up.
        "8a7w2a12w4a4w2a12w2a11w2a3w4d 3w.."
        # Take the newly opened east passage and loop around for blue.
        "8w2d2w4a2w2d24w2j2w2a13w2d21w2d3w2d2w 3w4a5w2aw2a12w"
        "2a6w2a24w2a3w2d4w2a2w2d4w2a5w2a5w"
        # Use the switch behind the guard and take the north exit.
        "2j3w 8a5w2a4w2d7w2a4w2d 5w2d3w4a3w2d5w 6w2a7w2a 4w4d3w "
    )
    check_route(rom, disk, palette, "E1M5", path, "lab", 9400, "E1M6",
                "HP101 AR002 B038 S012 R000 C000 ------ -3----")


def check_central(rom, disk, palette):
    path = (
        # Go east for red, then southwest through the red door for blue.
        "2a2w2d15w4d11w2d21w2a26w8a29w2d22w2a22w2a16w w2a9w4d11w2a8w2d3w"
        # Use the blue door and operate the southeast switch.
        "8a5w2a8w2d8w4a8w2d11w2d9w2a15w2a2w 6w4d2w2a9w2d8w2d"
        "2w2a23w2dw2a10w 4w2d8w2d3w2a8w2d2w2a7w2a4w4d15w2d2w"
        "2a3w2a15w2d10w4d4w4a "
        # Head back through the newly opened room for yellow.
        "4a4w4a10w2a16w2d2w2d3w2a14w4a8w2a3w4d3w2a18w2d15w2aw"
        # Open the yellow door and press the north switch.
        "8aw2d14w2a15w2a8w2a3w2a8w2d2w2a7w2a14w2dw2a16w2d5w"
        "2a11w2d3w2d6w4dw 4w4a11w4a3w2d12w2aw4d21w2d6w4a6w2d15w2a2w2dw "
        # Take the low west passage to the switch in the pit.
        "6a2w2a16w2d12w2a5w4d18w4a4w2d4w2d7w2a6w2d2w4aw4d6j"
        "3w2d3w2d5w2d2w2a5w4d3w "
        # Clear the spectres and use the exit.
        "4aw4a11w2d5w2d30j10w 3w2d3w2d "
    )
    check_route(rom, disk, palette, "E1M6", path, "central", 14000, "E1M7",
                "HP103 AR003 B014 S032 R000 C000 ------ ------")


def check_computer(rom, disk, palette):
    path = (
        # Ride the east lift and clear the yellow room.
        "3w2aw 4w2d9w2a6w2a12w2d8w2a2w2d17w2dw4aw..4a9w6j4w"
        "4a6w4d3j4w4d3j3w"
        # Go southwest to the second lift.
        "8a3w4a6w2d11w2d8w 7w2aw2d16w4a10w2a2w2d10w2a6w2d10w"
        "2d6w2d6w2d2w2a11w2d8w2d6w2aw2d4w2a6w2d13w2dw2aw 4w"
        "2a6w2d7w2a9w2a 3w.."
        # Clear the red room and return to the lift.
        "4d2w2a7w2a5w4d7w4d4dw4a2j4a2w4d2j4dw4a3j8w8a8w4a6w"
        "2a4w2a5w2d3w2d3w"
        # Open the red door and reach over the ledge for blue.
        "4a3w2d9w2d7w2a7w2d12w2d2w2a5w2a6w2d7w2aw2d2w2a9w2a"
        "10w2d2w2a6w2a6w2a12w2a5w2d10w2a6w 4w2a6w4d29w2d3w4a"
        "5w2a 6w2a2w2d5w2aw2d4w"
        # Open the blue door and circle around to the rear switch.
        "8a4w4aw4d16w4d11w2d2w2a22w4a7w2d12w2d12w2a8w2aw2aw"
        "2d 10w4d19w2a4w4d8w2d15w4d4w4d3w2a8w2a10w2a2w2d3w "
        # Pass through the eastern gate to the exit.
        "8a5w2a2w2d8w2d8w2d3w4a4w4a15w2a8w4a4w2d10w4d13w2d7w"
        "2d5w4a11w2dw w2a2w2a2w2d3w2dw2a "
    )
    check_route(rom, disk, palette, "E1M7", path, "computer", 13400, "E1M8",
                "HP103 AR006 B031 S020 R000 C000 ------ -3----")


def check_anomaly(rom, disk, palette):
    from tfont.reader import read

    path = (
        # Lower the wall, pick up the shotgun and shells and ride the lift.
        " 4w2a9w2d5w4a18w 9w4a17w6d4w4d2w2a13w2aw2a46w 3w.."
        # Select the shotgun and kill both barons at close range.
        "6w2a5w2d3.15j6d5w4a5w2a15j"
        # Cross the lowered wall, build the stairs and resume in the trap.
        "6a2w4d2w2d48w2a3w2aw4d ..4d3w4a23wf"
    )
    screenshot(rom, disk, palette, "E1M8", route_keys(path), "anomaly", frames=10500)
    shot = do.BUILD / "anomaly.ppm"
    font = ROOT / "sw/font/screen.tfont"
    assert read(shot, font, at=(128, 90), size=(16, 1)) == ["Episode complete"]
    status, = read(shot, font, at=(60, 520), size=(51, 1))
    assert 0 < int(status[2:5]) <= 10 and "B050 S038" in status, status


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
    parser.add_argument("--teleport", action="store_true", help="compare E2M1 teleport with its destination")
    parser.add_argument("--episode", action="store_true", help="run every Episode 1 route from a fresh start")
    routes = {
        "progression": ("E1M1", check_progression),
        "plant": ("E1M2", check_nuclear_plant),
        "refinery": ("both E1M3 exits", check_refinery),
        "military": ("E1M9", check_military),
        "command": ("E1M4", check_command),
        "lab": ("E1M5", check_lab),
        "central": ("E1M6", check_central),
        "computer": ("E1M7", check_computer),
        "anomaly": ("E1M8 through episode completion", check_anomaly),
    }
    for flag, (description, _) in routes.items():
        parser.add_argument("--" + flag, action="store_true", help="walk " + description)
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
    selected = [check for flag, (_, check) in routes.items() if args.episode or getattr(args, flag)]
    if selected or args.screens or args.pistol or args.enemies or args.weapons or args.teleport:
        _, count, offset = struct.unpack_from("<4sII", raw)
        lumps = {n.rstrip(b"\0"): p for p, _, n in struct.iter_unpack(
            "<II8s", raw[offset:offset + count * 16])}
        p = lumps[b"PLAYPAL"]
        palette = set(struct.iter_unpack("BBB", raw[p:p + 768]))
        if args.teleport:
            check_teleport(rom, disk, palette, raw)
        for check in selected:
            check(rom, disk, palette)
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
