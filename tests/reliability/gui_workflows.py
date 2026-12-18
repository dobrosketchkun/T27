"""Desktop-only workflows, persisted preferences, save decisions and idle cost."""
from pathlib import Path
import json
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run(image=None):
    do.require_conda_env()
    if image is None:
        do.cargo_build_fast()
        image, _ = do.assemble("sw/kernel")
    do.tas_module()
    import mkimage
    from ui_reader import locate
    from tas.generated import isa
    from PIL import Image

    def key(code, modifiers=1):
        return f"\x1b[{code};{modifiers}u"

    def launch(name, keys="", frames=900, source=None):
        shot = do.BUILD / (name + ".ppm")
        after = do.BUILD / (name + ".timg")
        result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()),
            "--disk", str(source or image), "--disk-out", str(after), "--frames", str(frames),
            "--mouse", "", "--screenshot", str(shot), "--stats"],
            input=keys.encode(), capture_output=True, timeout=150)
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        Image.open(shot).save(shot.with_suffix(".png"))
        instructions = int(re.search(rb"(\d+) instructions over", result.stderr)[1])
        return shot, after, mkimage.read_tree(after.read_bytes()), instructions

    short, _, _, before = launch("desktop-idle-200", frames=200)
    long, _, _, after = launch("desktop-idle-400", frames=400)
    assert locate(short, "Applications", [0, 0, 1280, 48])
    assert locate(short, "Terminal", [0, 60, 1280, 660]) is None, "fresh boot opened a terminal"
    idle = (after - before) / 200
    assert 0 <= idle <= 3000, f"steady desktop used {idle} instructions/frame"

    # Reopening the main menu raises its existing window; Escape dismisses it
    # completely rather than uncovering another launcher underneath.
    repeated = "\0" * 80 + key(32, 3) + "\0" * 100 + key(32, 3) + "\0" * 80 + "\x1b"
    shot, _, _, _ = launch("desktop-single-menu", repeated, frames=450)
    assert locate(shot, "Applications", [0, 60, 1280, 660]) is None

    # Shutdown from the menu saves work without restoring the menu itself.
    menu_shutdown = "\0" * 80 + key(32, 3) + "\0" * 100
    menu_shutdown += key(9, 2) + "\0" * 10 + key(9, 2) + "\0" * 10 + "\r"
    shot, menu_disk, tree, _ = launch("desktop-menu-shutdown", menu_shutdown, frames=650)
    assert "launcher" not in do._guest_text(tree["settings"][1], "workspace")
    shot, _, _, _ = launch("desktop-menu-reboot", source=menu_disk, frames=200)
    assert locate(shot, "Applications", [0, 60, 1280, 660]) is None

    # All application starts go through the graphical launcher. There is no
    # shell command or host-authored document in this workflow.
    start = "\0" * 80 + key(32, 3) + "\0" * 100 + "write\n" + "\0" * 120
    saved = start + "Hello from the desktop.\n\x13" + "\0" * 160 + "note\n" + "\0" * 100
    shot, disk, tree, _ = launch("desktop-saved", saved)
    assert do._guest_text(tree["workspace"][1], "note.txt") == "Hello from the desktop.\n"
    assert locate(shot, "/workspace/note.txt", [0, 48, 1280, 140])

    closing = saved + "Changed" + "\0" * 30 + key(isa.KEY_F4, 3) + "\0" * 40
    shot, _, tree, _ = launch("desktop-unsaved", closing)
    assert locate(shot, "Save changes before closing?")
    assert locate(shot, "Keep editing")
    assert do._guest_text(tree["workspace"][1], "note.txt") == "Hello from the desktop.\n"
    shot, _, tree, _ = launch("desktop-cancel-save", closing + "\x1b" + "\0" * 20 + "\x13", frames=1000)
    assert do._guest_text(tree["workspace"][1], "note.txt") == "Hello from the desktop.\nChanged"
    # Tab from the default Save action reaches Discard; Enter confirms it.
    shot, _, tree, _ = launch("desktop-discard", closing + "\t" + "\0" * 20 + "\r", frames=1000)
    assert do._guest_text(tree["workspace"][1], "note.txt") == "Hello from the desktop.\n"
    assert locate(shot, "/workspace/note.txt", [0, 48, 1280, 200]) is None

    settings = "\0" * 80 + key(32, 3) + "\0" * 100 + "settings\n" + "\0" * 120
    spaced = "\0" * 10
    # Light -> Dark, Standard -> Larger, Apply, background list -> Midnight,
    # Shift+Tab back to Apply. Both pointer-free navigation and persistence.
    controls = spaced.join(["\t", "\t", "\r", "\t", "\t", "\r", "\t", "\t", "\t", "\r"])
    controls += "\0" * 100 + spaced.join(["\t", "\x1b[B", key(9, 2), "\r"])
    shot, dark_disk, tree, _ = launch("desktop-dark", settings + controls, frames=1000)
    assert mkimage._word_at(tree["settings"][1]["appearance"][1], 0) == 4
    assert mkimage._word_at(tree["settings"][1]["desktop"][1], 0) == 1
    assert locate(shot, "Interface text", style=1, ink=(232, 238, 247))
    # The running Settings task has its sliders symbol, not the generic app grid.
    # This also catches truncated /system/... process identities in the kernel.
    assert max(abs(a-b) for a,b in zip(Image.open(shot).getpixel((383, 19)), (232, 238, 247))) <= 2
    shot, _, tree, _ = launch("desktop-dark-reboot", settings, source=dark_disk, frames=600)
    assert locate(shot, "Interface text", style=1, ink=(232, 238, 247))

    # Insert and delete in the middle across column 9. Force a full repaint
    # by selecting everything and returning to exactly the same position.
    left = key(isa.KEY_LEFT)
    edited = start + "old" + "\x01" + "abcdefXYZ" + left * 3 + "ghijk"
    edited += "q\x08" + key(isa.KEY_DELETE)
    quick, _, _, _ = launch("write-edit", edited, source=dark_disk, frames=700)
    selected, _, _, _ = launch("write-selection", edited + "\x01", source=dark_disk, frames=700)
    full, _, _, _ = launch("write-repaint", edited + "\x01" + key(isa.KEY_RIGHT) + left * 2,
                           source=dark_disk, frames=700)
    assert locate(quick, "Native | line 1, column 12", style=1, ink=(232, 238, 247))
    # The first cell of the selection uses opaque dark blue paper.
    origin = locate(selected, "abcdefghijkYZ", style=3, ink=(232, 238, 247))
    assert origin and Image.open(selected).getpixel(origin) == (54, 74, 111)
    assert Image.open(quick).tobytes() == Image.open(full).tobytes()

    workspace_keys = settings + controls + "\0" * 80 + spaced.join(["\t", "\t", "\r"])
    shot, _, tree, _ = launch("desktop-workspace", workspace_keys, frames=1100)
    assert "settings" in do._guest_text(tree["settings"][1], "workspace")
    assert locate(shot, "Workspace saved for next startup", style=1, ink=(232, 238, 247))
    shot, _, tree, _ = launch("desktop-shutdown", workspace_keys + "\0" * 80 + "\t\r", frames=1200)
    assert locate(shot, "Applications", [0, 0, 1280, 48], style=1, ink=(232, 238, 247)) is None
    (do.BUILD / "desktop-idle.json").write_text(json.dumps({
        "start_frames": 200, "end_frames": 400, "instructions_per_idle_frame": idle,
        "limit": 3000,
    }, indent=2))
    print(f"ok: graphical launch/edit/save, cancel/discard decisions, keyboard settings, dark reboot, workspace save/shutdown; idle {idle:.1f} instructions/frame")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
