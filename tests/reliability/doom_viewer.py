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


def check_raw(rom, disk, raw, expected):
    # Raw File Transfer represents each octet as one little-endian T27
    # word. Values through 255 fit entirely in the low tryte.
    data = bytearray(len(raw) * 6)
    data[::6] = raw
    target = disk.with_name("raw.timg")
    target.write_bytes(mkimage.install(disk.read_bytes(), "doom.wad", bytes(data), False))
    output = guest(rom, target)
    rows = [line for line in output.decode().splitlines() if re.match(r"^E\dM\d ", line)]
    assert doom.check_ok(output) and rows == expected, output
    print("ok raw and packed IWAD map data agree", flush=True)


def check_errors(rom, disk, raw):
    doom.validate_game(raw)
    demo = bytes([109, 2, 1, 1, 0, 1, 0, 1, 0, 1, 0, 0, 0, 25, 0, 0, 0, 128])
    assert doom.demo_start(demo) == [1, 1, 3, 0]
    first, start = doom.read_demo(Path("demo1"), raw)
    assert start == [1, 5, 4, 0] and len(first) == 14 + 4 * 1710
    for broken in (demo[:-1], demo + b"abcd", demo[:10] + bytes([1]) + demo[11:],
                   demo[:13] + bytes([128]) + demo[14:], demo * 8000):
        try:
            doom.demo_start(broken)
        except ValueError:
            continue
        raise AssertionError("invalid demo accepted")
    for invalid, message in [(b"PWAD", "complete DOOM IWAD"), (raw[:12], "directory"),
                             (raw.replace(b"E1M1\0", b"MAP1\0"), "episode-based"),
                             (raw.replace(b"TITLEPIC", b"TITLEBAD"), "TITLEPIC")]:
        try:
            doom.validate_game(invalid)
        except ValueError as exc:
            assert message in str(exc), exc
        else:
            raise AssertionError(message)
    # Exercise errors in the guest independently of the desktop launcher.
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


def check_route(rom, disk, palette, start, keys, label, frames, destination, stats):
    from tfont.reader import read

    screenshot(rom, disk, palette, start, keys, label,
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


def command_keys():
    path = (
        # Open the first door and pick up blue.
        "4w 15w2d10w2d4w2a12w2a18w2a9w2a8w2dw2a13w2a3w"
        # Cross the southwest lock and turn north for yellow.
        "4d7w2d19w2a4w2a22w2d3w w2d5w2d6w2d24w2d5w2a4w4a5w2d5w2d8w2dw"
        # Raise the crossing, unlock the yellow door and use the exit.
        "4a6w4d3w2d7w4a 4dw2aw w2aw2d8w2d5w4a2w4a18w2d2w2a3w 5w "
    )
    return route_keys(path)


def check_command(rom, disk, palette):
    check_route(rom, disk, palette, "E1M4", command_keys(), "command", 3200, "E1M5",
                "HP104 AR000 B060 S004 R000 C000 ------ ------")


def military_keys():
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
    return route_keys(path)


def check_military(rom, disk, palette):
    check_route(rom, disk, palette, "E1M9", military_keys(), "military", 11500, "E1M4",
                "HP100 AR001 B014 S000 R000 C000 ------ ------")


def lab_keys():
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
    return route_keys(path)


def check_lab(rom, disk, palette):
    check_route(rom, disk, palette, "E1M5", lab_keys(), "lab", 9400, "E1M6",
                "HP101 AR002 B038 S012 R000 C000 ------ -3----")


def central_keys():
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
    return route_keys(path)


def check_central(rom, disk, palette):
    check_route(rom, disk, palette, "E1M6", central_keys(), "central", 14000, "E1M7",
                "HP103 AR003 B014 S032 R000 C000 ------ ------")


def computer_keys():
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
    return route_keys(path)


def check_computer(rom, disk, palette):
    check_route(rom, disk, palette, "E1M7", computer_keys(), "computer", 13400, "E1M8",
                "HP103 AR006 B031 S020 R000 C000 ------ -3----")


def anomaly_keys():
    path = (
        # Lower the wall, pick up the shotgun and shells and ride the lift.
        " 4w2a9w2d5w4a18w 9w4a17w6d4w4d2w2a13w2aw2a46w 3w.."
        # Select the shotgun and kill both barons at close range.
        "6w2a5w2d3.15j6d5w4a5w2a15j"
        # Cross the lowered wall, build the stairs and resume in the trap.
        "6a2w4d2w2d48w2a3w2aw4d ..4d3w4a23wf"
    )
    return route_keys(path)


def campaign_keys():
    # Let the guest finish loading the new map before the next key batch.
    return ("\0" * 360).join([
        progression_keys(), nuclear_plant_keys(), refinery_keys(True), military_keys(),
        # Only 17 bullets remain after E1M6. Use the carried shotgun.
        command_keys(), lab_keys(), central_keys(), "3" + computer_keys(), anomaly_keys(),
    ])


def check_anomaly(rom, disk, palette):
    screenshot(rom, disk, palette, "E1M8", anomaly_keys(), "anomaly", frames=10500)
    check_ending("anomaly", "B050 S038")


def run_fixture(rom, disk, label, extra=(), *, argument=None):
    from doom_motion import compile_fixture

    if label in ("campaign", "finales", "shores", "inferno", "flesh"):
        replay = Path(__file__).with_name("doom_replay.t27").read_text()
        extra = [*extra, ("replay.t27", replay)]
    program = compile_fixture(Path(__file__).with_name(f"doom_{label}.t27"), extra)
    command = f"{label} {argument}" if argument else label
    fixture = disk.with_name(f"{label}.timg")
    fixture.write_bytes(mkimage.install(disk.read_bytes(), label, program, True))
    limit = "3000000000" if label == "journey" else "1000000000"
    result = subprocess.run([str(do.FAST_CLI), "--rom", str(rom), "--disk", str(fixture),
                             "--max-steps", limit, "--stats"], capture_output=True,
                            input=f" {command}\n exit\n".encode(), timeout=300, check=True)
    (do.BUILD / f"{command.replace(' ', '-')}-cli.log").write_bytes(result.stdout + result.stderr)
    assert f"{label} passed".encode() in result.stdout.splitlines(), result.stdout
    assert b"died:" not in result.stdout and b"bye" in result.stdout.splitlines(), result.stdout
    steps = re.search(rb"(\d+) instructions", result.stderr)
    assert steps, result.stderr
    print(f"ok {label} guest, {int(steps[1]):,} instructions", flush=True)
    return result.stdout


def check_campaign_cli(rom, disk):
    """Skip presentation delays and let the guest verify each transition."""
    # Retain deliberate platform waits. Shorter gaps only drain the GUI
    # queue or space out shots, which the fixture advances to completion.
    route = re.sub(r"\x00{350,}", ".", campaign_keys()).replace("\0", "")
    assert re.fullmatch(r"[wasdjf3. ]+", route)
    source = f'func campaign_input() -> word {{ return "{route}" }}'
    run_fixture(rom, disk, "campaign", [("route.t27", source)])


# Pistol starts on the original medium-difficulty maps. A period waits
# for movers, spaces press Use, digits in brackets select weapons.
FINALES = {
    "E2M8": (
        # Two stair switches, east launcher, north rocket cache.
        "8a 2d3w6a 4a2w4d5w4d2w4a11w11s4d2w4d3w4d 4d3w4a4w4a3w4d15w"
        "4a3w4a8w4a6w4a8w4a3w4d8w4a10w4d15w4a20w4d3w4a[5]50j"
    ),
    "E3M8": (
        # Take plasma and follow both raised outer walkways to the cells.
        "4w 57w 4w4d3w4a2w4a3w4d28w4a11w2d12w2d12w4a17w2d6w2a16w4a15w"
        "4aw4d7w4aw4d7w4aw4d7w4aw4d7w4aw4d7w4a13w2d14w2d7w"
        "4a28w4a29w4d11w2a12w2a12w4d17w2a6w2d16w4d15w"
        "4dw4a7w4dw4a7w4dw4a7w4dw4a7w4dw4a7w4d12w2a13w2a10w"
        "8w2a17w2d7w[5]7j[6]98j"
    ),
    "E4M8": (
        # Recessed switch, red skull, bridge switch.
        "19w4d2w 2s4a6w4d16w2a19w2a3j11w 8w21s8a2j2w2d19w3j9w2j3w2d10w"
        "4d7w2d9w[3]2ajw4a2w 3w6jw .3s"
        # Southern teleport, plasma, stairs and supply lifts.
        "2a9w2a7w4d14wj9w2d19wj6wj5w2d12w2dj2a12wj5w 11w2a30wj5w4a8w"
        "8s4a15w4a10w4a20w2s4d29w4a11w 2w2s4d5w 2w4s 4d2w4d53w"
        # Ride down to the yellow skull and back up, then teleport home.
        "4a22w6j8w4d5w4d2w4aw 4a3w4d6wj4w.4d[5]12j[3]2j30w27s4d4w 4d2w4a3w.6w4a10w4a6w4a9w"
        # Build the steep stairs and approach the mastermind from the north.
        "2a9w2djw4d 3w6jw .3s4a4w2d9wj2d5w4a25w 16w4d6w4a15w4a6w[6]120j.4w4a11w"
    ),
}


COMMAND_CENTER = (
    "2w 3j25w6a12w2aw2dw2d5w4d19w2d3w2a2w2d4w2d9w2aw2a 7w [3]4j[1]12j3w4d4w4a26w2d5"
    "s6d8w4d10w4d27w[1]j12w2d6w2a16w4d8w2dj2aw4a 6w4d10w 10w2a6w2a"
)


SHORES = {
    # Deimos Anomaly
    "E2M1": (
        "12w4d33w4d4w4a14w4d2j28w28s4a14s4d4s4a31s4a5w4a3w12w2d2j17w4aw3s4d12w4d40w4d"
        "17w6jw2d5w2d13w6j8w4d2w4a4w4a2w4a 4d12w10w4a3w .3s6d11w[3]3j2a3j6w3d10w3a8w4a"
        "12w2aw2a[3]3j8w 6w4dw4a2w2d2w4a13w4d3j5w .2s4d6w4a4w4d15w[1]40jw .13s4d4w4d12w"
        "4d4w4w.9w 3w[2]6j4w "
    ),
    # Containment Area
    "E2M2": (
        "13w2a3w2d18w2a4w2a18w2dw2d14w2aw2d13w42w2a6j2a2w 2s4d10w.8w2d4w2a13w2d8w2d27w"
        "2a5w2a9w2a3w2a62w2a6w2a18w2d3w2a25w2a4w2d5w2d6w2d6w4a3w2a2w2a7w4d 5w4d4w 6w10s"
        "4d5w2aw2a8w2dw2d2w2d3w2d5w2a4w2a5w24w2a3w2d8w2d3w2a12w2d6w2d60w2a6w2a 6w4d10w"
        "4d10w .9s4d10w4a13w4a15j4d2w4a10w 7w "
    ),
    # Refinery
    "E2M3": (
        "18w2d9w2d2w2a2w2a15w2d3w2dw2aw2a18w2d4w2d5w2d8w2d10w2a5w2a10w 3w2d2w2d3w2a3w6a"
        "w2a5w2d2w4a10w2d11w2d10w2a2w2a5w2a5w2a18w2d3w2dw2a3w2d13w2d3w2d3w2a5w2a6w2d3w"
        "2a w2d4w2d4w2aw2d10w2a3w2a7w2a11w2d7w2aw2a3w2a5w2a2w2d2w2d2w2aw2a10w2d2w2d3w2a"
        "2w2aw2d2w2d2w2aw2a5w2dw2d20w2a5w2a6w2dw2d2w2d5w2d4w 10w[1]15j8w "
    ),
    # Deimos Lab
    "E2M4": (
        "2d3w2a12w9w2a12w2a76w2d13w2a9w4a12w2d5w2a 10w4a5w4d4w2a 6a6w4d3w.3w6s4a3w4a4w"
        "4d10w2d6j2a6j15w4d3w2d3w2aw2aw2a26w2a5w2d 9w2d11w2a6w2a4w2d3w6d3w2d3w2a5w2d6w"
        "2a2w2a2ww 14w4a9w2d14w2d5w2d2w2d8w2d10w2a6w2a11w2d4w8d8w2dw2a .4aw2d7w2dw4d ."
        "2a8w2aw4dw4d .2a8w2d2w4d3w2d6w6a2w2s2a6w2a3w4a2w2a8w2aw2a8w2aw2a8w2d26w2s4d2w"
        "4a5w2d3w2d11w2a5w2w2a11w4d .3s3w2s2w2d3w2d12w2a2w2d3w2a4w2a11w [1]2w6j2w6j5w "
    ),
    # Take the south stairs to the normal exit or go west to the secret teleport.
    "E2M5_normal": COMMAND_CENTER + (
        "4w4a6w 10w2d2w2d9w2a2w2a3w2aw2a8w2d3w2d4w2d3w2d10w2d3w2a 2w2a6w2d4w2a4w2a10w2aw2a3w2d3w2d6w 8"
        "w[3]3j14w2a2w2a10w2dw2dw2aw2a11w4a 12w2aw2d 3w4d22w4d6w4a30w6aw2a12w2d3w2d3w2d7w2d15w2d10w2d4w2aw2a 5w "
    ),
    "E2M5": COMMAND_CENTER + "8w4d 21w2d3w2d14w2a2w2a4w4d 2w2jw4d4w .4s4d3w 3w4d7w4d4wj11w8awj4w 7w19w 4w ",
    # Fortress of Mystery, all three skulls
    "E2M9": (
        "2s4d25w 50w 2w4aw 4dw4a3w5s4aw4a 2w2s4a5w 2w2s4a4w 2w"
    ),
    # Halls of the Damned, blue then red then yellow
    "E2M6": (
        "17w4d7w4d12w [5]3j[2]16j8w 8s4d7w4a6w4d16w4d18w2d10w2a18w2d4w2aw4dw4a .4d3w4a"
        "14w9s6d15w2d5w2aw2a8w2a5w2d6w2d4w2d6ww 6d3w2d7w2aw2a8w2a11w2d2w4a6w2a7w2a2w4d "
        "3w5w2dw6aw2dw2d2w2d2w2a4w2a15w2a3w2a2ww4aw2aw2a4w2d4w2d10w2a4w2a6w2d26w2dw4a9w"
        "2a2w2a3w2d2w2d5w2a2w2d5w2d2w4a 4ww2d3w2d4w2d5w2a7w2a4w2a2w2a4w4a3w6dw2dw2d2w2d"
        "4w2dw2d4w2d9w2d4w2a4w2a2w2a2w 4w2d3w2d3w2aw2a2w2d5w2a4w2a3w2d6w2d5w2a33w4aw 9j"
        "13w[3]j4w4aww 2w4a 8aj17w2w2d6w2dw2d41w4d3w2d2w 4w4a2w2d5w2d11w2d4w2d3w3s2a4s"
        "2a11s2a5s2a2s4d3s 3s6d3w4a40w2a3w2a4w2a17w3w4d 4s4a14w 3w2d3w2d28w2a10w2a19w2a"
        "13w2a4w2d2w2a8w2aw2d 4w4dw 3w 3w2w 6w "
    ),
    # Spawning Vats, lower the red key and raise the exit bridge
    "E2M7": (
        "5w2a4w2dw4a9w[1]15j[2]w2a2w2a6w6j4w2d6w2d3w6j16w2dw2d28w2a2w2aw4dw .3w4a2w 2s4d2w2d"
        "2w2a7w2a4w2a3w2d15w2d14w2a2w6a14w2a20w2a2w2d2w2d10w2d3w2a27w2aw5w2a16w2dw2a2w"
        "2a6w2a10w2d3w2d9w2dw2dw2a7w2a4ww4a4w2a2w4dw2dw[1]15j2w2d2w2d7ws4a3w [1]4w15j2w4a3w"
        "2a14w2a6w2d4w2aw2a2w2a2w4d6w2d2w2d7w15w2a7w2a5w4d 2ww6j13w2d3w2dw 10w2a2w2d4w"
        "2aw2aw4dw4a2w6j2w .4s4a7w6j3w6w 1w2a4w2a13w 3w2aw2a17w2a6w2a8w5w4d w6j4w4d2w "
        "3w4dw .2w .3s4dw4w4d4w4a9w 3w "
    ),
    "E2M8": FINALES["E2M8"],
}


EREBUS = (
    "2a28w2a2w2d30w2d21w2a3w2d7w2d6w3w2d34w2d36w2a4w2a11w2aww 4w7w4a5w 3w"
)


INFERNO = {
    # Hell Keep, use the east lift and follow the outer passage
    "E3M1": (
        " .16w2dw2a5w2a10w2d5w 4dw4a2w2a 6dw2aw2a6w2d12w2a 2w4w2d11w2d3w 3w2aw2a8w15j2w"
        "2a4w2a24w15j8w2d6w2a14w2dw2a[1]15j6w4d 18w 18w4aw4d13w4dw4aw [2]12j8w 2w.5w"
    ),
    # Slough of Despair, blue skull and lowering switch
    "E3M2": (
        "7w2d5w2a16w2d3w2a9w2d14w2d7w2a10w2d7w2a5w2d6w2a4w2a10w2d14w2d4ww6d2w2d5w2a12w"
        "2a14w4a10w2a12w2d8w4d 2w .3s4a4a[1]10jw4d12w"
    ),
    # Pandemonium, ride the lift back with blue
    "E3M3": (
        "9w2a6w2d12w2d3w2a11w2dw2d10w4d3w2aw2a12w2dw2d6w2d3w2d4w2a8w2d3w2aw2a5w2d3w2dws"
        "2a3s2a5s2ds2d3s2a8s2d4s2a3s2a2s.8a3w2aw2a13w2dw2d3w4a9w2a8w2a21w2d4w2d13w2d11w"
        "2d6w2d7w2a9w2a2w2aw2dw2d14w2d9w2d16w2a2w2d6w2aw2a8w2d5w2d4w2a3w2d 4w2aw2a2w2aw"
        "2d4w2dw2a 5w"
    ),
    # House of Pain, blue then yellow then red
    "E3M4": (
        "28w2a2w2a4w2d2w2dw2d2w2d 4w2aw2a13w2d3w2a4w2d3w2a 2dw2d2w2aw2d2w2d8w2a10w2a8w"
        "2a28w2a16w2d12w4a27w2dw6d18w2dw2a9w4d8w2dw2d23w2a5w2d 6w2a[1]6j2d2w6j2w2d6j2a"
        "3w 5w4a11w4d5w4a3w4a4w4d19w4d8w2aw2aw2a5w2a3w4d8w2a3w2d2w2d3w2a2w2a3w2d2w4d2w "
        "4a2s4d2w4a 4d6s4a 4d2s4a2w4d 4a2w2a2w2d8w2d4w2d5w2d3w6aw2aw2a7w2a3w2a8w2aw2a"
        "10w2a4w2a8w2d3w2d12w 3w8d12w2a3w2a2w2a2w2a6w2d2w2d 5ww2aw2a9w2aw2a21w2d4w2d2w"
        "2dw2d 3w4a5w4a12w 9w"
    ),
    # Unholy Cathedral, western bars and teleporter, yellow skull, north switches
    "E3M5": (
        "4w2a7w2d13w2a2w2d 10w4a4w2d6w2d8w 2w2a4w2a3w2aw2d16w2d3w4w[1]15j3w15j4w3a15j3d"
        "5ww2d3w 4w2dw2d6w2a6w2a8w2a3w2d12w2a3w4d2aw4a6w2d2w2d 4w2d5w2a2w2d2w2a3w2a3w."
        "2d10w4d20w6a2w2dw2d6w2d9w2d3w6d16w16s6a2a4w2a3w2aw2d16w2d3w12w2d8w4d5w2dw4a7w"
        "2a9w4dw3w.10w2w4d8w4d 15s8a .4a11w2d6w2a5w5s2d6s2a3s4a30ww2a9w3a2jd9w4d9w4a6w"
        "4d2w 5w2a16w2d2w2a8w2aww 5w4a12w 2w"
    ),
    # Run to the blue skull teleport or blast back across the moat with a rocket.
    "E3M6_normal": EREBUS + (
        "2w2dg2w2s3s4d3w2d5w2a3w2d2w2a3w2a8w2d10w11j6w8d10w2a8w2dw2aw2a17w2d[3]3j2dw4a6j6w 2dw 6d"
        "20w2a4w2a3w2d7w2d10w4d26w2d12w2d27w2d3w2a6w4d2w2d3w2d4w2a2w2a 2w4a3w 6w"
    ),
    "E3M6": EREBUS + "2d2s2d6s4a[5]j8a ",
    # Warrens, trigger the false exit and return with both skulls
    "E3M9": (
        " .16w2dw2a5w2a10w2d5w 4dw4a2w2a 6dw2aw2a6w2d12w2a 2w4w2d11w2d3w 3w2aw2a8w15j2w"
        "2a4w2a24w15j8w2d6w2a14w2dw2a[1]15j6w4d 18w 18w4aw4d13w4dw4aw [2]12j8w 2w.5w."
        "22w4a2w4d29w2d4ww5s2a29s4a2s4d13s15s8a 11w4a36w3s4a8w4a[1]3w10j2w10j5w4dw4d3wj"
        "2wj5w4d8w2d7w10j13w2d4w2a4w2aw2a2w2d2w4a46w2d10w2d11w4d 15w4a11w 16w4d8w4a7wa"
        # Use the close switch, step across its line and use the red door behind it.
        "4jd14w2a16w2a16w2d3w4w4j2w4j2a48w6dw2d36w2a20w2a26w2d3w2d12w2aw4d30w2aw4d w 2w2d"
        "w2aww"
    ),
    # Limbo, raise the bridges via the red teleport rooms
    "E3M7": (
        "19w2a37w2a14w2d2w2a3w4a5w2a31w2a3w2d13w2d13w2a5w2dw6d16w2d14w2a32w2a3w2d2w2d3w"
        "2d2w2d12w2d2w2a63w2a3w2a8w 4w2w2d8w2aw2d5w2d2w4a4w2a8w2a5w4d18ww2a2w2a13w2a6w"
        "2dw2d4w2aw2dw2d2w2aw2a8w2a2w2d3w2dw2d2w2aw2a4w2a2w2a2w2dw2d9w2a7w2a2w4a2w4d 3w"
        " 4s8a3j9w2d2w2d4ww3w2d4w2d4w2d6w2d23w2d14w2d7w2a3w2a2w4a 4w14w4d2w 2s4d13w4w4d"
        "2w2d3w2d7w2a14w2a23w2a6w2a4w2a4w2a3ww4dw6dw2a4w2a2w2a9w2a32w2a3w4d5w4d13w2d2w"
        "2a10w2a28w2a[3]3j3w7w2a14w2d10w2aw2a3w4a 3w2a2w4a 4a2w3w4d2w2d10w2dw2a2w2a15w"
        "4d 3w2d9w2jww4a3w2dj2w2s2a3s4a9w3w4a2w2a13w2a12w19w2a2w2d 3w4w2d2w2a2w2a6w2dw"
        "4a 3w4d3w 3s4a3s4ds2a6s2d2s2d2s2a3s4w4a39w2d10w2d3w2d5w2d8w2a4w2a11w2d2w2d2w4d"
        " 4w4w 7w2j13w 4w"
    ),
    "E3M8": FINALES["E3M8"],
}


PERFECT_HATRED = (
    "3w4a3j4w4d7wg4d2w 2s8a[3]jg4aw5dga2w4dw4d2w4aj5w[6]40j2w8s5dga4a2w4a4w4a2w4d8w4d"
    "23w[3]2j13ww4d3j4w4a7wg4a2w 2s4dj4wgd2ja7wd2ja2w4d5w4aw3dg5wd6w4d4wa3ja2wd2wd2w2"
    "d3w2aw2a2w4d5w2d3j2w4a4w2aw2d3w2a2w2a3w2d4w2d3w2d5w4j4wa2ja2wd[6]40j6waw7sw4a4w4"
    "d7wg[3]j4wgaj2waj4wj3w2d2w .2w4d5w2aw2d5w2aw2a6w.6s2ds2d5s2as2d5s4a2s6dgj2w2d4w4"
    "a4w "
)


FLESH = {
    # Cross the lift gap in both directions for the keys.
    "E4M1": (
        "7w2a9w2d11w2dw2d12j10w .10s2as2a11s2a9s2d2aw2d2w2d7w2d[3]6j12w4d7w4a5w4a16wj6w"
        "2j15wdja4w4a6w6s4d14s4aw d3ja3w.g9w2a2w2aw2dw2d6w2d4w2d3w4a g2a5w2a2w4d2ww5a ."
        "5d5w4d4w4j4w4a2j4w13s8a4a2w4dg4d6w4a10w4a3w4d12w4d8w2a4w2a9w2a7w2a5w4d 7w4aw4d"
        "w"
    ),
    # After the telefrag, head north for the normal exit or race the lift southwest.
    "E4M2_normal": PERFECT_HATRED + (
        "10w4a6w 9w[3]6j12w4d9j4w4a 12w8j12w 15j8w "
    ),
    "E4M2": PERFECT_HATRED + "3w4d20w4d11w4a11w4d3w4a3w ",
    # Run onto the yellow skull walkway and take the centre teleport.
    "E4M9": (
        "2aw2a2w2aw2a9w4d18w4aw8ag15w15s8ag4a7w4d2w .24w6a14w2a3w4dw2d2w2d9w2w4a4w4a2w "
        ".7w2a4w2a3jw4dw "
    ),
    # Lower the red skull, return via the western pad and open the blue gate.
    "E4M3": (
        "2a4w2aw2d6w2d30w2a7w2a17w2a5w2a4w2d2w2d7w .5w2j6w4a3w4d13w4d5w2w4a3w4a2w4a .4w"
        "40j10w8a8w2d13w2d10w2aw2d .5w5w2aw2a8w2a4w2a4w2dw2w[3]2s4d6wj2aj2d5wa .d6w6j6w"
        "2a3w4d3w4d2w2d5w2dw2a17w2a2w4a4w2aw2d5w2d33w2dw2d .2a6w2a8w2d2w2dw2aw2aw2a4w2a"
        "w4d3w4d8w2d2w2d8w2awj2d4w .j4wj2w2a3w2a12w2aw2dw2d7w2d9w2aw"
    ),
    # Lower the red skull gates, ride the central lift twice and clear the exit bars.
    "E4M4": (
        "4w .9w[3]2w j4w.w .5w2d11w2dw4dw2aw2a3w2aw2a10w2a15w2a3w.4a2w 4w.7w2d12w2d9w2a"
        "2w.6a9w2a3w2a3w2a5w2dw4a .11w2dw2d8w2d2w2a 6a8w2d12w.4w4a8w4a4w .4dj6w2d14w2dw"
        "4a 6a8w2d12w.15w"
    ),
    # Collect all three skulls and run along the narrow path to yellow.
    "E4M5": (
        "2aw2a2w2a4w2a12w2d10w2a6w2d4w2d4a4w2a3w2d8w .4w6ww2dw2d14w2d4w2d5w .13w2a5w2dw"
        "2d6w2d2w4a 4w.4w4d8w8a16w4a10w4d16w2a4w2a9w2d3w2dw .12w4a2w4d5w4d6w6w15j3w3w2a"
        "w2a13w2d4w2d12w2aw2aw4a4w4d .[6]12j7w2w4a14w.14s4a9w4a4w4d2w3w4d5w2a7w2a10w2a"
        "11w2a .5wg4dgg10w4a8w3dj3a3w4a3w .2j6ww2a3w2d2w2ag8ag2d2w2a9w18w4a .6ww2aj4w2a"
        "5w4d "
    ),
    # Use the four-way lift, collect the skulls and defeat the Cyberdemon with plasma.
    "E4M6": (
        "8wd3w2a3jw[3]aw2a4w2a5wj3w3ajdj5w4d3w2d3w2aw2a3w2a3wajd2a3w2dw2a11w2a3w2d6w2dw"
        "2a3w2a4w2a2w2d2w2d2w2d4w2d3w6dw2d3w2a4w4a4w2a4w2d4w2a3w2aw2d2w4dw2a2w4a6w2a2w"
        "2d13w4d4w4dj4d4w4d6w2awg2d4w4dw4a 8w.w5wg7w3j4wj7w4w6j6w3aj6dj3a3w30s4d4w4d5w"
        "2ag2a3w4d4w4d 8w.wj3wj5w.j2w.8s4a3j10w[6]40j3w2w2s4a2w .2s4a17w[3]2j6w .10s4a"
        "14w.15j4w.15s8ag6w4a3w4d3w4d 8w.ww2d2w2a5w2a3w2a5w2aw2a14w2a5w2d3w.3s4d6w2d6w"
        "2a7wgw4aw2a10w4d4w4d .j5w .5s4a10w2a4wgj7w2d7waj3d17wjw4a2w4d5wd[6]16ja10w16j"
        "2w4a2w2a3w2a[3]j5w2aj2dj8wj4wdja5w2d4w2a3wd[6]28j[3]3j[2]20j3ww.3s7d5w2d5w2a"
        "12w2d2w2dw2d2w2d17w2a6w2a8wg4d8w4dw4aw 8w.w8w2a2w2a3w4a5w4dw4a4w4d2ws4d[6]160j"
        ".4a17w4d2w2a3w2a7w2a5w2d "
    ),
    # Take the west pad for red and use the recessed switch to raise the exit bridge.
    "E4M7": (
        "9w2aw2d2w2a4w2a7w2d3w4a2w2a9w2aw2dw2w.7w[3]j13w.3w4dg4d5w2aw2a4w2a10w2d3w2a4w"
        "2a10w9w2aw2d2w2dw2d10w2a4w2a8w2dw2a .18wj4a2w4d2w2a11w2a28w2a3w2a5w2d2w2a .4w"
        "4a2djaawj 5w.2dj2a5wj3w .2dj2a2w .4dw4a8j[2]48j3w .2aw2a2w4d4w2d3w2ag15w4a12w"
        "4a "
    ),
    "E4M8": FINALES["E4M8"],
}


def expand_route(route):
    route = re.sub(r"(\d+)([wasdj])", lambda m: m[2] * int(m[1]), route)
    return re.sub(r"\[([1-7])\]", r"\1", route)


def check_routes(rom, disk, label, routes):
    source = []
    for name, path in routes.items():
        route = expand_route(path)
        assert re.fullmatch(r"[wasdjg1-7. ]+", route)
        source.append(f'func path_{name}() -> word {{ return "{route}" }}')
    run_fixture(rom, disk, label, [("routes.t27", "\n".join(source))])


def check_finale_screen(rom, disk, palette, name):
    from tfont.reader import read
    route = expand_route(FINALES[name])
    keys = ("\0" * 120).join(route[i:i + 48] for i in range(0, len(route), 48))
    keys = keys.replace("j", "\0" * 50 + "j" + "\0" * 260).replace(".", "\0" * 720)
    label = name + "-end"
    screenshot(rom, disk, palette, name, keys, label, frames=len(keys) + 1900)
    assert read(do.BUILD / f"{label}.ppm", ROOT / "sw/font/screen.tfont",
                at=(128, 90), size=(16, 1)) == ["Episode complete"], name


def check_views(rom, disk):
    """Compare all four headings at every start against the classic IWAD baseline."""
    baseline = Path(__file__).with_name("doom_views.txt").read_text().splitlines()
    assert len(baseline) == 36
    for episode in range(1, 5):
        output = run_fixture(rom, disk, "render", argument=f"E{episode}M1")
        rows = [line for line in output.decode().splitlines() if line.startswith(f"E{episode}M")]
        assert len(rows) == 9, rows
        for index, row in enumerate(rows):
            expected = baseline[9 * (episode - 1) + index]
            assert row == expected, (expected, row)
    print("ok 144 starting views", flush=True)


def frame_rates(trace):
    # This disk has one initialization flush followed by eleven journal
    # commits (two per batch plus the result). Time between the last
    # flush of the opening commit and the first flush of the closing one.
    # Decline to guess if the filesystem or trace format changes.
    events = [(int(a), int(b)) for a, b in re.findall(
        rb"^flush start_us=(\d+) end_us=(\d+) ", trace, re.MULTILINE)]
    if len(events) != 1 + 11 * 4:
        return None
    spans = [events[i + 1][0] - events[i][1] for i in (4, 12, 20)]
    if min(spans) <= 0:
        return None
    walks = [events[i + 1][0] - events[i][1] for i in (28, 36)]
    assert min(walks) >= 999_000, ("walk ended early in host time", walks)
    print("Host ms including last redraw:", *(round(span / 1000, 1) for span in walks))
    return tuple(round(16_000_000 / span, 2) for span in spans)


def benchmark_frames(rom, disk):
    from doom_motion import compile_fixture

    program = compile_fixture(Path(__file__).with_name("doom_frame.t27"))
    bench = do.BUILD / "frame.timg"
    out = do.BUILD / "frame-result.timg"
    bench.write_bytes(mkimage.install(disk.read_bytes(), "bench", program, True))
    run = subprocess.run([str(do.FAST_GUI), "--rom", str(rom), "--disk", str(bench),
                          "--disk-out", str(out), "--steps", "100000", "--time", "now",
                          "--frames", "5900", "--input-trace",
                          "--screenshot", str(do.BUILD / "frame.ppm")],
                         input=b" bench\n", capture_output=True, timeout=180, check=True)
    (do.BUILD / "frame.log").write_bytes(run.stderr)
    tree = mkimage.read_tree(out.read_bytes())
    assert "speed" in tree, "frame benchmark failed, see frame.ppm"
    data = tree["speed"][1]
    assert len(data) == 22 * 6
    walks = [tuple(mkimage._word_at(data, i + j) for j in range(6)) for i in (10, 16)]
    for size, (frames, tics, dx, dy, _, _) in zip(("640x400", "1000x625"), walks):
        print(size, "one second holding W:", frames, "redraws,", tics, "tics, delta", dx / 65536, dy / 65536)
        assert frames > 0 and tics == 35 and dy != 0
    assert walks[0][1:] == walks[1][1:], ("movement varies with window size", walks)
    print("Average guest ms per turn frame: render, compose, upload and present")
    for i, size in enumerate(("640x400", "1000x625")):
        print(size, *(round(mkimage._word_at(data, 3 * i + j) / 16, 2) for j in range(3)))
    print("1000x625 live with eight tics per frame: simulation, render, compose, upload and present")
    print(*(round(mkimage._word_at(data, i) / 16, 2) for i in range(6, 10)))
    rates = frame_rates(run.stderr)
    if rates:
        print("Host FPS (640x400 turn, 1000x625 turn, 1000x625 live)", *rates)
    else:
        print("Unrecognized flush trace, host FPS unavailable")


def benchmark_views(rom, disk):
    output = run_fixture(rom, disk, "render")
    rows = re.findall(rb"^E1M[1-9](?: \d+){4}$", output, re.MULTILINE)
    assert len(rows) == 9, output
    print("Map and guest milliseconds at start, +90, +180, +270 degrees")
    for row in rows:
        print(row.decode())


def check_campaign(rom, disk, palette):
    keys = campaign_keys()
    screenshot(rom, disk, palette, "E1M1", keys, "campaign", frames=len(keys) + 4000,
               destination="E1M8")
    check_ending("campaign", "B017 S040")


def check_ending(label, ammo):
    from tfont.reader import read

    shot = do.BUILD / f"{label}.ppm"
    font = ROOT / "sw/font/screen.tfont"
    assert read(shot, font, at=(128, 90), size=(16, 1)) == ["Episode complete"]
    status, = read(shot, font, at=(60, 520), size=(51, 1))
    assert 0 < int(status[2:5]) <= 10 and ammo in status, status


def nuclear_plant_keys():
    """Collect the red card, use the lock and fight through both ambushes."""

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
    return replay(route)


def check_nuclear_plant(rom, disk, palette):
    from tfont.reader import read

    arrival = screenshot(rom, disk, palette, "E1M2", nuclear_plant_keys(), "plant", frames=4800,
                         destination="E1M3")
    status, = read(do.BUILD / "plant.ppm", ROOT / "sw/font/screen.tfont", at=(60, 520), size=(51, 1))
    assert status.rstrip() == "HP101 AR000 B061 S020 R000 C000 ------ ------", status
    assert arrival == screenshot(rom, disk, palette, "E1M3", label="refinery"), "wrong E1M3 spawn"


def progression_keys(exposure=0):
    """Walk E1M1, optionally waiting inside the first door under fire."""

    # Approach the first door, cross the zigzag bridge, skirt the barrel
    # and imp, then turn west in the exit room and use the switch.
    route = ("w" * 20 + "dddd" + "w" * 7 + "aaaa" + "w" * 14 + "ddddwwwwww "
             + "w" * 17 + "ddddwwwwaaaa" + "w" * 17 + "ddwwwwwaa" + "w" * 9
             + "dddd" + "w" * 38 + " wwwwwwwaaaawwwdddd" + "w" * 10
             + "ddddwwaaaawww wwwwwddddww ")
    if exposure:
        stop = route.index(" ") + 18
        return replay(route[:stop]) + "\0" * exposure + replay(route[stop:])
    return replay(route)


def walk_to_exit(rom, disk):
    from doom_motion import compile_fixture

    path = progression_keys().replace("\0", "")
    extra = [("route.t27", f'func hangar_path() -> word {{ return "{path}" }}')]
    program = compile_fixture(Path(__file__).with_name("doom_walk.t27"), extra)
    fixture = disk.with_name("walk.timg")
    previous = disk.with_name("at-exit.timg")
    fixture.write_bytes(mkimage.install(disk.read_bytes(), "walk", program, True))
    run = subprocess.run([str(do.FAST_CLI), "--rom", str(rom), "--disk", str(fixture),
                          "--max-steps", "500000000", "--disk-out", str(previous)],
                         input=b" walk\n exit\n", capture_output=True, timeout=180, check=True)
    assert b"walk passed" in run.stdout.splitlines(), run.stdout
    print("ok Hangar player movement and exit checkpoint", flush=True)
    return previous


def check_app(raw, exit_checkpoint):
    """Boot the player UI, save, rebuild, continue and finish a live level."""
    rom, disk = doom.build(raw, desktop=True, filename="game-desktop.timg")
    app = disk.with_name("player.timg")
    previous = disk.with_name("player-out.timg")
    app.write_bytes(disk.read_bytes())

    def boot(label, keys, frames, save=False, mouse=""):
        shot = do.BUILD / f"app-{label}.ppm"
        command = [str(do.FAST_GUI), "--rom", str(rom), "--disk", str(app),
                   "--mouse", mouse, "--frames", str(frames), "--screenshot", str(shot)]
        if save:
            command += ["--disk-out", str(previous)]
        subprocess.run(command, input=("\0" * 400 + keys).encode(),
                       capture_output=True, timeout=240, check=True)
        return shot

    # Compare actual composed pixels against independent WAD column decoding.
    from PIL import Image
    _, count, offset = struct.unpack_from("<4sII", raw)
    directory = {name.rstrip(b"\0").decode("ascii", "replace"): pos for pos, _, name in
                 struct.iter_unpack("<II8s", raw[offset:offset + 16 * count])}
    pal = directory["PLAYPAL"]
    colours = list(struct.iter_unpack("BBB", raw[pal:pal + 768]))

    def expect(shot, name, x, y, large=False, palettes=None):
        if palettes is None:
            palettes = [colours]
        pos = directory[name]
        width, _, left, top = struct.unpack_from("<HHhh", raw, pos)
        with Image.open(shot) as frame:
            pixels = frame.load()
            for col in range(width):
                index = pos + struct.unpack_from("<I", raw, pos + 8 + 4 * col)[0]
                while raw[index] != 255:
                    row, size = raw[index:index + 2]
                    for i, value in enumerate(raw[index + 3:index + 3 + size]):
                        px = 52 + 2 * (x - left + col)
                        py = 132 + 2 * (y - top + row + i)
                        if large:
                            px = 138 + ((px - 52) * 1004 + 639) // 640
                            py = 88 + ((py - 132) * 628 + 399) // 400
                        if len(palettes) > 1:
                            palettes[:] = [p for p in palettes if pixels[px, py] == p[value]]
                        assert palettes and pixels[px, py] == palettes[0][value], (shot, name, px, py)
                    index += size + 4
        print("ok", shot.stem, name, flush=True)

    expect(boot("title", "", 580), "TITLEPIC", 0, 0)
    # Interrupt the first demo before its death/credits transition.
    demo = boot("demo", "\0" * 500 + "\x1b", 1900)
    # Interrupting playback can freeze a damage or pickup flash. Require
    # a single matching IWAD palette across both the menu and status bar.
    demo_palettes = [list(struct.iter_unpack("BBB", raw[p:p + 768]))
                     for p in range(pal, pal + 14 * 768, 768)]
    expect(demo, "M_NGAME", 97, 64, palettes=demo_palettes)
    expect(demo, "STTPRCNT", 90, 171, palettes=demo_palettes)
    menu = boot("menu", "\x1b", 1300)
    expect(menu, "M_NGAME", 97, 64)
    expect(menu, "M_QUITG", 97, 144)
    # Maximize before play captures the mouse. Compare the entire menu
    # except the cursor and animated skull. Client is 1272 x 628.
    maximize = ";".join(["0,0,-"] * 900 + ["647,111,l"] * 2 + ["647,111,-"])
    large = boot("large", "\x1b", 1600, mouse=maximize)
    with Image.open(menu) as normal, Image.open(large) as full:
        small, big = normal.load(), full.load()
        for y in range(628):
            for x in range(1004):
                u, v = x * 640 // 1004, y * 400 // 628
                if 130 <= u < 170 and 118 <= v < 158 or 500 <= x < 545 and y < 64:
                    continue
                assert big[138+x, 88+y] == small[52+u, 132+v], (x, y)
            assert big[137, 88+y] == big[1142, 88+y] == (0, 0, 0)
    play = boot("large-play", "\x1b" + "\0"*850 + "\n\n\n", 2350, mouse=maximize)
    with Image.open(play) as full:
        assert len(full.crop((138, 88, 1142, 173)).getcolors(1024)) >= 2
    expect(play, "STTNUM5", 16, 171, large=True)
    expect(play, "STTPRCNT", 90, 171, large=True)
    print("ok maximized menu and play", flush=True)
    # Start with a mouse click, select the first episode and Hurt Me Plenty.
    mouse = ["0,0,-"] * 1000 + ["285,275,l"] * 5 + ["285,275,-"] * 5
    keys = "\x1b" + "\0" * 750 + "\n\n" + "\0" * 500
    shot = boot("save", keys + "\x1bs\n\nhangar\n", 2700, save=True, mouse=";".join(mouse))
    expect(shot, "STTNUM5", 16, 171)
    expect(shot, "STTPRCNT", 90, 171)
    entries = mkimage.read_tree(previous.read_bytes())["data"][1]["apps"][1]["doom"][1]
    assert "doom.sav" in entries
    doom.carry_save(app, previous)
    load = "\x1bl\n\n" + "\0" * 500
    # One shot via the standalone Control key, one via the left button.
    fire = "\x1b[-12;5u\x1b[-12;1;-1u"
    automap = boot("automap", load + "\t" + fire, 2200)
    expect(automap, "STTNUM4", 16, 171)
    expect(automap, "STTNUM9", 30, 171)
    expect(automap, "STCFN069", 0, 158)
    aim = ["0,0,-"] * 1600 + ["134,0,l", "134,0,-"]
    shot = boot("mouse", load + fire, 2300, mouse=";".join(aim))
    expect(shot, "STTNUM4", 16, 171)
    expect(shot, "STTNUM8", 30, 171)
    # A missing expression patch leaves a solid black hole in STBAR.
    with Image.open(shot) as frame:
        face = frame.crop((348, 472, 396, 526))
        assert len(face.getcolors(48 * 54)) > 12, "missing face after firing"

    # Slide along the diagonal into the west corner and back against
    # the wall. Aim at the left barrel, then fire four individual shots.
    position = (load + "\x1b[44;1u" + "\0" * 520 + "\x1b[44;1;-1u"
                + "\x1b[115;1u" + "\0" * 270 + "\x1b[115;1;-1u")
    aim = ["0,0,-"] * 1999 + ["194,0,-"] * 201
    before = boot("barrel", position, 2420, mouse=";".join(aim))
    clicks = ["194,0,l"] + ["194,0,-"] * 119
    after = boot("spent", position, 3120, mouse=";".join(aim + clicks * 4))
    expect(after, "STTNUM4", 16, 171)
    expect(after, "STTNUM6", 30, 171)
    # The barrel projects to x=312..337 at this angle. Check the
    # green lid against the exposed stone floor, above the weapon.
    def green_pixels(shot):
        with Image.open(shot) as frame:
            pixels = frame.load()
            return sum(g > r and g > b for x in range(316, 332) for y in range(185, 207)
                       for r, g, b in [pixels[52 + x, 132 + y]])

    assert green_pixels(before) > 40 and green_pixels(after) < 10, "barrel still visible"
    print("ok Hangar barrel cleared", flush=True)

    # The guest replay reaches the switch with the same 35 Hz commands.
    # Resume its save and verify the actual exit, restart and intermission.
    doom.carry_save(app, exit_checkpoint)
    route = " "
    result = boot("results", load + route, 2000)
    expect(result, "WIOSTK", 50, 50)
    expect(result, "WIOSTI", 50, 68)
    expect(result, "WISCRT2", 50, 86)
    expect(result, "WITIME", 16, 168)
    expect(result, "WIPAR", 176, 168)
    # Quit, relaunch from the desktop, load the same slot and continue.
    mouse = ["0,0,-"] * 1800 + ["76,23,l"] * 6 + ["76,23,-"] * 6
    quit_game = load + "\x1bq\ny"
    relaunch = quit_game.ljust(1650, "\0") + "doom\n" + "\0" * 700
    advance = relaunch + load + route + "\0" * 450 + "   " + "\0" * 300 + "\t"
    next_map = boot("next", advance, 5700, mouse=";".join(mouse))
    expect(next_map, "STTPRCNT", 90, 171)
    # The automap prints the destination's actual name in the WAD font.
    x = 0
    for letter in "E1M2":
        name = f"STCFN{ord(letter):03d}"
        expect(next_map, name, x, 158)
        x += struct.unpack_from("<H", raw, directory[name])[0]


def check_live(rom, disk, palette):
    """Play the entire first map on the desktop with AI and floor damage enabled."""
    from tfont.reader import read

    def finish(label, exposure):
        screenshot(rom, disk, palette, "E1M1", progression_keys(exposure), label,
                   frames=3000, destination="E1M2", freeze=False)
        status, = read(do.BUILD / f"{label}.ppm", ROOT / "sw/font/screen.tfont",
                       at=(60, 520), size=(51, 1))
        assert status.startswith("HP") and "B050" in status, status
        return int(status[2:5])

    quick = finish("live", 0)
    exposed = finish("live-hit", 550)
    assert 0 < exposed < quick <= 101, (quick, exposed)
    print(f"ok E1M1 live, arrival HP {quick} and {exposed} after exposure", flush=True)


def check_progression(rom, disk, palette):
    from tfont.reader import read

    keys = progression_keys()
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
    # Restore the dead guard, collected weapon, opened door and position
    # after visiting another map. The guest re-reads the original geometry.
    restored = screenshot(rom, disk, palette, "E2M5", "ww " + take + "k]l",
                          "checkpoint", frames=1800)
    shot = do.BUILD / "checkpoint.ppm"
    assert read(shot, font, at=(128, 90), size=(19, 1)) == ["Checkpoint restored"]
    status, = read(shot, font, at=(60, 520), size=(51, 1))
    assert restored == ready and "B047 S004" in status and "-3----" in status, status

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
    for i, kind in zip(places, (2022, 2023, 2024, 2025, 2045)):
        struct.pack_into("<hhhHH", data, i, -1536, 2360, 0, kind, 7)
    fixture.write_bytes(mkimage.install(disk.read_bytes(), "doom.wad", doom.pack(data), False))
    normal = screenshot(rom, disk, palette, "E2M5", "ww ", "unpowered")
    bright = exercise(fixture, "powers", "", "2 Pistol", "B050", "SIVLB")
    assert normal != bright, "light amplification had no effect"
    exercise(fixture, "berserk", "wwww1j", "1 Fists", "B050", "KILL")
    print("ok E2M5 drops, weapons, projectiles and power-ups", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wad", type=Path, nargs="?", default=ROOT / "_local/DOOM.WAD")
    parser.add_argument("--screens", action="store_true")
    parser.add_argument("--app", action="store_true", help="test menus, save, continue and intermission")
    parser.add_argument("--live", action="store_true", help="finish E1M1 with enemies and hazards active")
    parser.add_argument("--pistol", action="store_true", help="test the classic E2M5 doorway encounter")
    parser.add_argument("--encounter", action="store_true", help="test E2M5 return fire and E4M8 projectile dodging on the headless guest")
    parser.add_argument("--enemies", action="store_true", help="test E2M5 damage, death and restart")
    parser.add_argument("--weapons", action="store_true", help="test drops and weapon selection on E2M5")
    parser.add_argument("--teleport", action="store_true", help="compare E2M1 teleport with its destination")
    parser.add_argument("--render-check", action="store_true", help="compare 144 classic IWAD view checksums")
    parser.add_argument("--starts", action="store_true", help="exercise 36 live starts on all three skills")
    parser.add_argument("--frame-bench", action="store_true", help="measure full desktop turn frames at two sizes")
    parser.add_argument("--render-bench", action="store_true", help="measure 36 Episode 1 first-person views")
    parser.add_argument("--flesh", action="store_true", help="play all nine episode four maps on the headless guest")
    parser.add_argument("--inferno", action="store_true", help="play all nine episode three maps on the headless guest")
    parser.add_argument("--shores", action="store_true", help="play all nine episode two maps on the headless guest")
    parser.add_argument("--finales", action="store_true", help="play E2M8, E3M8 and E4M8 on the headless guest")
    parser.add_argument("--finale-screen", choices=FINALES, help="replay one finale on the desktop")
    parser.add_argument("--episodes", action="store_true", help="exercise exit and boss triggers in all four episodes")
    parser.add_argument("--campaign-cli", action="store_true", help="run the campaign without rendering")
    parser.add_argument("--campaign", action="store_true", help="play all nine maps in one session")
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
    check_raw(rom, disk, raw, rows)
    check_errors(rom, disk, raw)
    if args.starts:
        for episode in range(1, 5):
            run_fixture(rom, disk, "starts", argument=f"E{episode}")
    if args.render_check:
        check_views(rom, disk)
    if args.frame_bench:
        benchmark_frames(rom, disk)
    if args.render_bench:
        benchmark_views(rom, disk)
    if args.finales:
        check_routes(rom, disk, "finales", FINALES)
    if args.encounter:
        run_fixture(rom, disk, "encounter")
    if args.flesh:
        check_routes(rom, disk, "flesh", FLESH)
    if args.inferno:
        check_routes(rom, disk, "inferno", INFERNO)
    if args.shores:
        check_routes(rom, disk, "shores", SHORES)
    if args.episodes:
        run_fixture(rom, disk, "episodes")
    if args.campaign_cli:
        check_campaign_cli(rom, disk)
    selected = [check for flag, (_, check) in routes.items() if args.episode or getattr(args, flag)]
    if args.campaign:
        selected.append(check_campaign)
    if args.app:
        run_fixture(rom, disk, "game")
        run_fixture(rom, disk, "ending")
        run_fixture(rom, disk, "nightmare")
        run_fixture(rom, disk, "arsenal")
        run_fixture(rom, disk, "attacks")
        run_fixture(rom, disk, "feedback")
        run_fixture(rom, disk, "melt")
        run_fixture(rom, disk, "codes")
        run_fixture(rom, disk, "demo")
        run_fixture(rom, disk, "tally")
        check_app(raw, walk_to_exit(rom, disk))
    if args.live or args.finale_screen or selected or args.screens or args.pistol or args.enemies or args.weapons or args.teleport:
        _, count, offset = struct.unpack_from("<4sII", raw)
        lumps = {n.rstrip(b"\0"): p for p, _, n in struct.iter_unpack(
            "<II8s", raw[offset:offset + count * 16])}
        p = lumps[b"PLAYPAL"]
        palette = set(struct.iter_unpack("BBB", raw[p:p + 768]))
        if args.finale_screen:
            check_finale_screen(rom, disk, palette, args.finale_screen)
        if args.teleport:
            check_teleport(rom, disk, palette, raw)
        for check in selected:
            check(rom, disk, palette)
        if args.weapons:
            check_weapons(rom, disk, palette, raw)
        if args.live:
            run_fixture(rom, disk, "journey")
            check_live(rom, disk, palette)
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
