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
        "sessionctl open /system/write /workspace/note\n"
        + "\0" * 160 + "\x1bOS" + "\0" * 120 + "\x1b" + "\0" * 80
        # Move the caret off the first original glyph before pixel matching.
        + "\u00e9X\x13\x1b[F" + "\0" * 100)
    result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()), "--disk", str(image),
        "--disk-out", str(after), "--screenshot", str(shot), "--mouse", "", "--frames", "790"],
        input=do.desktop_keys(script).encode(), capture_output=True, timeout=120)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    import mkimage
    from ui_reader import locate
    tree = mkimage.read_tree(after.read_bytes())
    assert do._guest_text(tree["workspace"][1], "note") == "\u00e9Xseed\n", tree.get("workspace")
    assert locate(shot, "\u00e9Xseed", style=3) == (118, 248), shot
    assert "recovery" not in tree, "confined editor must not create global recovery state"
    print("ok: session-managed editor uses delegated document, chooser, persisted save and display")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
