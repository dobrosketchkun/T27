"""Real guest console cursor rendering, editor saving and piped paging."""
from pathlib import Path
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
    from tfont.reader import read
    from PIL import Image
    font = ROOT / "sw/font/screen.tfont"
    def launch(name, keys, source=image):
        shot = do.BUILD / (name + ".ppm")
        disk = do.BUILD / (name + ".timg")
        result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()),
            "--disk", str(source), "--disk-out", str(disk), "--frames", "700",
            "--mouse", "", "--screenshot", str(shot)],
            input=do.desktop_keys(keys).encode(), capture_output=True, timeout=180)
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        Image.open(shot).save(shot.with_suffix(".png"))
        return shot, disk
    shot, disk = launch("terminal-editor", "edit /terminal-note\n" + "\0"*80 + "alpha\nbeta\x13")
    text = read(shot, font, at=do.window_origin(1), size=(63, 3))
    assert text == ["Edit /terminal-note", "alpha", "beta"], text
    tree = mkimage.read_tree(disk.read_bytes())
    assert do._guest_text(tree, "terminal-note") == "alpha\nbeta"
    shot, _ = launch("terminal-pager", "echo page-content | pager\n" + "\0"*120)
    text = read(shot, font, at=do.window_origin(1), size=(63, 2))
    assert text == ["page-content"], text
    # Application paging keys must reach the pager instead of moving scrollback.
    paging = do.BUILD / "terminal-paging-input.timg"
    content = "".join(f"line-{i:02d}\n" for i in range(50))
    paging.write_bytes(mkimage.install(image.read_bytes(), "paging", mkimage._words([ord(c) for c in content]), False))
    shot, _ = launch("terminal-pager-page", "pager /apps/paging\n" + "\0"*100 + "\x1b[6~", paging)
    text = read(shot, font, at=do.window_origin(1), size=(63, 1))
    assert text == ["line-21"], text
    shot, _ = launch("terminal-pager-search", "pager /apps/paging\n" + "\0"*100 + "/line-40\n", paging)
    text = read(shot, font, at=do.window_origin(1), size=(63, 1))
    assert text == ["line-40"], text
    _, disk = launch("terminal-editor-cancel", "edit /discarded\n" + "\0"*80 + "unsaved\x03" + "\0"*80 + "echo resumed > /after-edit\nexit\n")
    tree = mkimage.read_tree(disk.read_bytes())
    assert do._guest_text(tree, "after-edit") == "resumed\n"
    assert "discarded" not in tree
    print("terminal graphical checks passed")
    return 0

if __name__ == "__main__":
    raise SystemExit(run())
