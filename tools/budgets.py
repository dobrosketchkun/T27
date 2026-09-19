"""What each screen case actually needs, rather than what it was given.

Bisects the frame count for every case and prints the smallest one that still
passes, so the numbers in tests/screen/cases.toml can be twice something
measured rather than whatever made a failure go away.

    python tools/budgets.py

It exists because they were once hand-widened: a case would fail, the frame
count would go up, and the failure would stop. The failures were real
keystrokes leaking into a window opened on somebody's desktop, and every
widening hid that a little further. Run this after anything that changes how
long the guest takes to do something -- and read the headroom column, because a
case at 1.0x is a case about to start failing for reasons that are nothing to
do with what it tests.
"""

import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "tools"))
from tfont.reader import read as read_screen

import tomllib

sys.path.insert(0, str(ROOT))
import do

GUI = str(ROOT / "build" / "rust" / "release" / "t27-gui.exe")
ROM = str(ROOT / "build" / "rom.bin")
DISK = str(ROOT / "build" / "kernel.timg")
FONT = str(ROOT / "sw" / "font" / "screen.tfont")
SHOT = str(ROOT / "build" / "budget.ppm")


def passes(case, frames):
    shot = pathlib.Path(SHOT)
    if shot.exists():
        shot.unlink()
    keys = case.get("type", "")
    mouse = case.get("mouse", "")
    if case.get("start_terminal"):
        keys = do.desktop_keys(keys)
        mouse = do.desktop_mouse(mouse)
        frames += 140
    command = [GUI, "--rom", ROM, "--disk", DISK, "--frames", str(frames),
               "--screenshot", SHOT, "--stats"]
    if "mouse" in case:
        command += ["--mouse", mouse]
    try:
        result = subprocess.run(
            command, capture_output=True,
            input=keys.encode("utf-8"), timeout=300)
    except subprocess.TimeoutExpired:
        return False
    if result.returncode or not shot.exists():
        return False
    # The same rule do.py uses, taken from do.py: two copies of where a window
    # lands is two things to get wrong.
    at = tuple(case.get("at", do.window_origin(case.get("window", 0))))
    if "offset" in case:
        at = (at[0] + case["offset"][0], at[1] + case["offset"][1])
    size = tuple(case.get("size", (63, 23)))
    if "screen" in case:
        try:
            got = "\n".join(read_screen(SHOT, FONT, at=at, size=size))
        except Exception:
            return False
        want = "\n".join(l.rstrip() for l in case["screen"].rstrip("\n").split("\n"))
        if got != want:
            return False
    from ui_reader import locate
    for check in case.get("ui_text", []):
        if locate(shot, check["text"], check.get("area"), check.get("style", 0),
                  tuple(check.get("ink", (38, 50, 71)))) is None:
            return False
    if "pixel" in case:
        width, _, pixels = do.read_ppm(shot)
        for x, y, *rgb in case["pixel"]:
            offset = (y * width + x) * 3
            if max(abs(a-b) for a,b in zip(pixels[offset:offset+3], rgb)) > 12:
                return False
    if "busiest" in case:
        import re
        m = re.search(rb"(\d+) a frame", result.stderr)
        if not m or int(m.group(1)) > case["busiest"]:
            return False
    return True


cases = tomllib.loads(
    (ROOT / "tests" / "screen" / "cases.toml").read_text(encoding="utf-8"))["case"]

for case in cases:
    given = case.get("frames", 4)
    if not passes(case, given):
        print(f"{case['name']:<28} given {given:>4}  FAILS AS GIVEN")
        continue
    low, high = 1, given            # high passes, low is unknown
    while low < high:
        mid = (low + high) // 2
        if passes(case, mid):
            high = mid
        else:
            low = mid + 1
    print(f"{case['name']:<28} given {given:>4}  needs {low:>4}  "
          f"headroom {given / low:.1f}x", flush=True)
