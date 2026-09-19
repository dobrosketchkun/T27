"""Exercise the actual Files search button and View-to-Paint pixel handoff."""
from pathlib import Path
import struct
import subprocess
import sys
import zlib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    image, _ = do.assemble("sw/kernel")
    import mkimage
    from tfont.reader import read

    def launch(name, disk, keys, mouse="", frames=450):
        shot = do.BUILD / (name + ".ppm")
        result = subprocess.run([
            str(do.FAST_GUI), "--rom", str(do.build_rom()), "--disk", str(disk),
            "--frames", str(frames + 140), "--mouse", do.desktop_mouse(mouse), "--screenshot", str(shot),
        ], input=do.desktop_keys(keys).encode("utf-8"), capture_output=True, timeout=180)
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        return shot

    # Drive the Files field and button, then read results from the new terminal.
    disk = do.BUILD / "cooperation-search.timg"
    disk.write_bytes(mkimage.install(image.read_bytes(), "search-note",
        mkimage._words([ord(c) for c in "a needle in native text\n"]), False))
    mouse = ["1100,650,-"] * 450
    mouse[140:144] = ["850,181,l"] * 4
    mouse[144:148] = ["850,181,-"] * 4
    mouse[230:234] = ["900,697,l"] * 4
    mouse[234:238] = ["900,697,-"] * 4
    command = "files /apps &\n"
    keys = command + "\0" * (165 - len(command)) + "needle"
    shot = launch("cooperation-search", disk, keys, ";".join(mouse))
    text = "\n".join(read(shot, ROOT / "sw/font/screen.tfont",
                          at=do.window_origin(3), size=(63, 23)))
    assert "/apps/search-note:1" in text and "Finished." in text, text

    # A tiny real PNG goes through View's decoder and the delegated native
    # stream, then Paint's canvas. A title alone would not prove pixel identity.
    colours = bytes((240, 20, 40, 20, 220, 60, 40, 60, 230, 240, 200, 30))
    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 2, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress((b"\0" + colours) * 2)) + chunk(b"IEND", b"")
    disk = do.BUILD / "cooperation-pixels.timg"
    disk.write_bytes(mkimage.install(image.read_bytes(), "handoff.png", mkimage._words(png), False))
    command = "sessionctl open /system/view /apps/handoff.png\n"
    shot = launch("cooperation-pixels", disk, command + "\0" * 200 + "e")
    width, _, raw = do.read_ppm(shot)
    origin = do.window_origin(3)
    # Paint centers a 4x2 picture in its 750x386 canvas view.
    x, y = origin[0] + 44 + 373, origin[1] + 38 + 192
    for row in range(2):
        for column in range(4):
            at = ((y + row) * width + x + column) * 3
            actual = raw[at:at + 3]
            expected = colours[column * 3:column * 3 + 3]
            assert max(abs(a - b) for a, b in zip(actual, expected)) <= 12, (row, column, actual, expected)
    print("ok: Files launches background content search; View hands exact decoded pixels to Paint")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
