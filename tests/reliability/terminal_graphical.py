"""Real guest console cursor rendering, editor saving and piped paging."""
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do

def scrollback():
    tas = do.tas_module()
    import mkimage
    from tfont.reader import read
    paths = [Path(__file__).with_name("terminal_scroll.t27"), ROOT / "sw/ulib/urt.t27"]
    code = do.tcomp_module().compile_sources([(p.as_posix(), p.read_text(encoding="utf-8")) for p in paths])
    asm, memory = tas.assemble_sources([("scroll.tasm", code),
        ("urt.tasm", (ROOT / "sw/ulib/urt.tasm").read_text())], origin=tas.generated.isa.PROGRAM_BASE)
    image = mkimage.build(do.build_texe("sw/kernel")[1], [("sh", tas.to_texe(memory, asm.entry()))],
        [(name, data) for name, data in do.system_files() if name == "screen"])
    disk = do.BUILD / "scroll.timg"
    after = do.BUILD / "scroll-after.timg"
    shot = do.BUILD / "scroll.ppm"
    disk.write_bytes(image)
    # The 23-row terminal starts at line 58. Page Up moves 22 rows.
    # Holding a drag across the second write checks both pixels and clipboard.
    # After 160 lines the 120-line ring has evicted everything before line 41.
    for mode, expected_top in (("stay", 36), ("follow", 66), ("evict", 41)):
        keys = "\0" * 160 + mode[0] + "\0" * 5 + "\x1b[5~"
        if mode == "follow":
            keys += "\0" * 710 + "f"
        first, last = (30, 42) if mode == "stay" else (42, 30)
        mouse = ["1100,650,-"] * 230 + [f"{first},90,l"] * 5 + [f"{last},90,l"] * 300 + ["1100,650,-"]
        result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()), "--disk", str(disk),
            "--disk-out", str(after), "--frames", "950", "--mouse", ";".join(mouse),
            "--screenshot", str(shot)], input=keys.encode(), capture_output=True, timeout=120)
        assert result.returncode == 0, result.stderr
        data = mkimage.read_tree(after.read_bytes())["scroll-report"][1]
        burst, later, count, a, b, _ = [mkimage._word_at(data, i) for i in range(6)]
        text = read(shot, ROOT / "sw/font/screen.tfont", at=do.window_origin(0), size=(41, 23), smooth=False)
        print(f"{mode}: 80 lines {burst} guest ms, additional output {later} guest ms")
        assert text[0] == str(expected_top) + "x" * 39, (mode, text)
        if mode == "evict":
            assert count == 0 and text[-1] == "63" + "x" * 39, (count, text)
        else:
            assert (count, a, b) == (2, ord("3"), ord("7")), (mode, count, a, b)
        if mode == "follow":
            assert text[21] == "07" + "x" * 39, text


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
    scrollback()
    print("terminal graphical checks passed")
    return 0

if __name__ == "__main__":
    raise SystemExit(run())
