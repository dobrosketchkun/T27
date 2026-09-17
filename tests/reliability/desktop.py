"""Use a confined graphical editor, its file dialog, and its persisted save."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    do.cargo_build_fast()
    image, _ = do.assemble("sw/kernel")
    after = do.BUILD / "desktop-confined.timg"
    shot = do.BUILD / "desktop-confined.ppm"
    script = ("mkdir /workspace\necho seed > /workspace/note\n"
        "runapp --scope /workspace /system/write /workspace/note\n"
        + "\0" * 160 + "\x1bOS" + "\0" * 120 + "\x1b" + "\0" * 80
        + "X\x13" + "\0" * 100)
    result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()), "--disk", str(image),
        "--disk-out", str(after), "--screenshot", str(shot), "--mouse", "", "--frames", "650"],
        input=script.encode(), capture_output=True, timeout=120)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    import mkimage
    from tfont.reader import read
    tree = mkimage.read_tree(after.read_bytes())
    assert do._guest_text(tree["workspace"][1], "note") == "Xseed\n", tree.get("workspace")
    origin = do.window_origin(2)
    words = list(read(shot, ROOT / "sw/font/screen.tfont", at=(origin[0]+14, origin[1]+38), size=(8, 1)))
    assert words == ["Xseed"], words
    assert "recovery" not in tree, "confined editor must not create global recovery state"
    print("ok: confined editor opens and dismisses its file chooser, edits, saves and displays workspace data")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
