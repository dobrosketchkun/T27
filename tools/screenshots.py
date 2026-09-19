"""The pictures in README.md, taken by driving the machine.

A screenshot nobody can retake goes stale: the window system moves a button,
the program grows a menu, and the picture in the README quietly becomes a
photograph of last month. These are scripted -- the same mouse and keyboard
scripts the screen tests use -- so `do.py shots` takes them all again.

Every one of them is the real system running: the front end opens no window
here, it runs a fixed number of frames and writes what was on the screen.
"""

from __future__ import annotations

import struct
import subprocess
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"

# Where paint puts things, so a script can click them by name rather than by
# a number somebody has to work out again after every change.
PAINT_X, PAINT_Y = 80, 156                      # its window, on the screen
PICTURE_X, PICTURE_Y = PAINT_X + 139, PAINT_Y + 61


def picture(x: int, y: int) -> tuple[int, int]:
    return (PICTURE_X + x, PICTURE_Y + y)


def swatch(i: int) -> tuple[int, int]:
    return (PAINT_X + 6 + (i % 10) * 18 + 8, PAINT_Y + 428 + (i // 10) * 18 + 8)


def nib(along: int) -> tuple[int, int]:
    return (PAINT_X + 536 + along, PAINT_Y + 437)


class Shot:
    """A mouse script and a key script, both one step a frame."""

    def __init__(self, typed: str = "") -> None:
        self.steps: list[str] = []
        self.keys: list[str] = list(typed)

    def wait(self, frames: int, x: int = 1180, y: int = 700, button: str = "-") -> None:
        for _ in range(frames):
            self.steps.append(f"{x},{y},{button}")
            if len(self.keys) < len(self.steps):
                # A frame with nobody typing, which is what a NUL means to the
                # front end. Without it the next key lands during the wait.
                self.keys.append("\0")

    def click(self, at: tuple[int, int], held: int = 6, after: int = 25) -> None:
        self.wait(4, *at)
        self.wait(held, *at, "l")
        self.wait(after, *at)

    def drag(self, points: list[tuple[int, int]], each: int = 6, after: int = 25) -> None:
        self.wait(4, *points[0])
        for point in points:
            self.wait(each, *point, "l")
        self.wait(after, *points[-1])

    def type(self, text: str) -> None:
        for character in text:
            self.wait(1)
            self.keys[len(self.steps) - 1] = character


# ── the shots ────────────────────────────────────────────────────────────
#
# Each one leaves the machine in the state it wants photographed. They are
# slow on purpose: a program the size of `paint` takes a couple of hundred
# frames to allocate its canvas and draw itself, and a script that clicks
# before it is up clicks on nothing.


def shot_shell(s: Shot) -> None:
    s.wait(40)
    s.type("asm /system/hello.tasm hello\n")
    s.wait(500)
    s.type("./hello\n")
    s.wait(150)
    s.type("df\n")
    s.wait(150)
    s.type("ps\n")
    s.wait(150)


def shot_files(s: Shot) -> None:
    s.wait(320)
    s.wait(200)


def shot_write(s: Shot) -> None:
    s.wait(150)
    s.type(
        "Balanced ternary: three states a trit, nine trits a\n"
        "tryte, twenty-seven trits a word. There is no bit\n"
        "anywhere in this machine.\n\n"
        "This editor is one of the programs it runs, written\n"
        "in the same language as the kernel, compiled by a\n"
        "compiler that now runs on the machine itself.\n"
    )
    s.wait(120)


def shot_paint(s: Shot) -> None:
    s.wait(200)
    s.click(swatch(11))                             # blue
    s.click(nib(60))
    s.drag([picture(60, 80), picture(140, 40), picture(240, 120),
            picture(340, 60), picture(430, 130)])
    s.click(swatch(8))                              # yellow
    s.click(nib(10))
    s.drag([picture(60, 200), picture(200, 230), picture(340, 200), picture(470, 250)])
    s.click(swatch(6))                              # red
    s.click((PAINT_X + 20, PAINT_Y + 42 + 4 * 33 + 15))     # the selection tool
    s.drag([picture(320, 150), picture(400, 200), picture(470, 260)])
    s.click((PAINT_X + 20, PAINT_Y + 42 + 2 * 33 + 15))     # the fill, which
    s.click(picture(400, 200), after=60)                    # stops at its edge
    s.click((PAINT_X + 20, PAINT_Y + 42 + 15))              # back to the pencil


def shot_view(s: Shot) -> None:
    s.wait(700)                                     # 950 by 700, decoded here


# A local protocol fixture keeps the screenshot reproducible without depending
# on an external capsule. DNS, TLS, page parsing and drawing remain guest work;
# the README identifies the pictured page as a local test capsule.
def shot_browse(s: Shot) -> None:
    s.wait(2400)


SHOTS = [
    ("shell", "", shot_shell),
    ("files", "files /system &\n", shot_files),
    ("write", "write /notes.txt &\n", shot_write),
    ("paint", "paint &\n", shot_paint),
    ("view", "view /system/tall.png &\n", shot_view),
    ("calc", "calc &\n", lambda s: (s.wait(150), s.type("sqrt(2)\n"), s.wait(200))),
    ("help", "/system/help &\n", lambda s: s.wait(500)),
    ("archives", "archives &\n", lambda s: s.wait(500)),
    ("launcher", "", lambda s: s.wait(400)),
    ("desktop", "", lambda s: s.wait(200)),
    ("settings", "", lambda s: s.wait(500)),
    ("settings-dark", "", lambda s: s.wait(1000)),
    ("browse", "browse gemini://geminiprotocol.net/ &\n", shot_browse),
]

# Keep the full guest frame so the desktop, panel and window placement remain
# visible and every screenshot has the same shape.
CROP = (0, 0, 1280, 720)


def read_ppm(path: Path) -> tuple[int, int, bytes]:
    raw = path.read_bytes()
    if not raw.startswith(b"P6"):
        raise ValueError(f"{path} is not a binary PPM")
    parts = raw.split(b"\n", 3)
    width, height = (int(n) for n in parts[1].split())
    return width, height, parts[3]


def write_png(path: Path, width: int, height: int, rows: list[bytes]) -> None:
    """Three bytes a pixel, no filtering, deflate. The standard library has
    the only hard part."""
    raw = b"".join(b"\x00" + row for row in rows)

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF))

    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def take(gui: Path, rom: Path, disk: Path, name: str, typed: str, build) -> Path:
    s = Shot(typed)
    build(s)
    s.wait(60)
    ppm = ROOT / "build" / "shot.ppm"
    import do
    typed_script = "".join(s.keys)
    mouse_script = ";".join(s.steps)
    frames = len(s.steps) + 4
    if name in ("desktop", "launcher", "settings", "settings-dark"):
        typed_script = "\0" * 80
        if name != "desktop":
            typed_script += "\x1b[32;3u"
            if name.startswith("settings"):
                typed_script += "\0" * 100 + "settings\n"
            if name == "settings-dark":
                spaced = "\0" * 10
                typed_script += "\0" * 120 + spaced.join(["\t", "\t", "\r", "\t", "\t", "\r", "\t", "\t", "\t", "\r"])
                typed_script += "\0" * 100 + spaced.join(["\t", "\x1b[B", "\x1b[9;2u", "\r"])
    else:
        if name != "shell":
            from tas.generated import isa
            typed_script += "\x1b[9;3u" + "\0" * 10 + f"\x1b[{isa.KEY_F9};3u" + "\0" * 60
            mouse_script += ";" + ";".join(["1200,700,-"] * 72)
            frames += 72
        typed_script = do.desktop_keys(typed_script)
        mouse_script = do.desktop_mouse(mouse_script)
        frames += 140
    result = subprocess.run(
        [str(gui), "--rom", str(rom), "--disk", str(disk),
         "--frames", str(frames), "--time", "1789821240", "--screenshot", str(ppm),
         "--mouse", mouse_script],
        input=typed_script.encode("utf-8"),
        capture_output=True,
        timeout=900,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "replace")[-400:])
    width, _, pixels = read_ppm(ppm)
    left, top, right, bottom = CROP
    rows = [pixels[(y * width + left) * 3 : (y * width + right) * 3]
            for y in range(top, bottom)]
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{name}.png"
    write_png(out, right - left, bottom - top, rows)
    return out


def take_all(gui: Path, rom: Path, disk: Path, wanted: list[str]) -> int:
    for name, typed, build in SHOTS:
        if wanted and name not in wanted:
            continue
        servers = []
        if name == "browse":
            import do
            resolver, _, servers = do._dns_and_greeting("capsule.test", "127.0.0.1", b"")
            port, capsule = do._gemini_capsule(
                "20 text/gemini\r\n# T27 documentation\n\n"
                "A desktop for a balanced-ternary computer.\n\n"
                "## Getting started\n"
                "=> /desktop Desktop and keyboard shortcuts\n"
                "=> /files Working with files\n"
                "=> /development Build programs on this machine\n\n"
                "## Inside the system\n"
                "The guest resolved this address, negotiated TLS,\n"
                "and rendered the page into its own window.\n\n"
                "This is a local test capsule.\n")
            servers += capsule
            typed = f"echo 127.0.0.1:{resolver} > /resolver\nbrowse gemini://capsule.test:{port}/ &\n"
        try:
            out = take(gui, rom, disk, name, typed, build)
        finally:
            for server in servers:
                try:
                    server.shutdown()
                except Exception:
                    server.close()
        print(f"  {out.relative_to(ROOT)} — {out.stat().st_size // 1024}K")
    return 0
