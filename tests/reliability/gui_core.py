"""Run desktop contracts in the guest and inspect persisted and visible output."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    tas = do.tas_module()
    _, paths = do.program_sources("sw/app/panel")
    sources = [(p.as_posix(), p.read_text().replace("func main()", "func panel_main()"))
               for p in paths if p.suffix == ".t27"]
    fixture = Path(__file__).with_suffix(".t27")
    sources.append((fixture.as_posix(), fixture.read_text()))
    assembly = do.tcomp_module().compile_sources(sources)
    asm, memory = tas.assemble_sources([("gui_core.tasm", assembly)] +
        [(p.as_posix(), p.read_text()) for p in paths if p.suffix == ".tasm"],
        origin=tas.generated.isa.PROGRAM_BASE)
    _, kernel, _ = do.build_texe("sw/kernel")
    import mkimage
    disk = do.BUILD / "gui-core.timg"
    after = do.BUILD / "gui-core-after.timg"
    shot = do.BUILD / "gui-core.ppm"
    disk.write_bytes(mkimage.build(kernel, [("session", tas.to_texe(memory, asm.entry()))], do.system_files()))
    # Shift+Tab from Save to Keep editing, then Tab from Cancel to Continue.
    # Close the third dialog with Alt+F4 and continue using the parent.
    pause = "\0" * 25
    keys = "\0" * 75 + pause.join(["\x1b[9;2u", "\r", "\t", " ", f"\x1b[{tas.generated.isa.KEY_F4};3u"])
    def capture(mouse):
        result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()), "--disk", str(disk),
            "--disk-out", str(after), "--frames", "360", "--mouse", mouse, "--screenshot", str(shot)],
            input=keys.encode(), capture_output=True, timeout=120)
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        return result

    result = capture("")
    tree = mkimage.read_tree(after.read_bytes())
    assert do._guest_text(tree, "gui-tested") == "ok", result.stdout.decode(errors="replace")
    width, height, pixels = do.read_ppm(shot)
    assert (width, height) == (1280, 720)
    # First surface starts at (24,60); title updates must leave its pixels intact.
    def expect(x, y, rgb):
        offset = ((60 + y) * width + 24 + x) * 3
        actual = pixels[offset:offset+3]
        assert max(abs(a-b) for a,b in zip(actual, rgb)) <= 2, (x, y, actual, rgb)

    expect(15, 80, (51, 102, 153))
    mark = (204, 68, 34)
    for n in range(6):
        expect(15 + n * 60, 273, mark)
    expect(5, 5, mark)
    expect(493, 293, mark)
    expect(20, 123, mark)
    for y in (0, 123, 177):
        expect(24, y, mark)
        expect(271, y, mark)
    for x in (25, 270):
        expect(x, 123, (211, 219, 232))
        expect(x, 177, (194, 205, 224))
        expect(x, 178, mark)
    expect(26, 123, (211, 219, 232))  # Front window's left edge.
    expect(50, 123, (85, 136, 187))
    expect(200, -1, (247, 249, 252))  # Upper title covers the lower divider.
    expect(15, -1, (211, 219, 232))
    expect(130, 18, (247, 249, 252))  # Title surface.
    expect(130, 28, (85, 136, 187))
    expect(95, 174, (211, 219, 232))
    expect(95, 176, (194, 205, 224))
    expect(95, 182, mark)
    # After the guest stops drawing, move across an edge, then park with
    # just one pixel visible. No wrapped rows or stale save-under pixels.
    capture("0,0,;" * 320 + "1279,400,;" * 20 + "1279,719,")
    parked = do.read_ppm(shot)[2]
    assert parked[-3:] != pixels[-3:], "cursor missing at bottom right"
    assert parked[:-3] == pixels[:-3], "moving the cursor changed the desktop"
    print("ok: idle pointer refresh, right and bottom clipping and restore")
    print("ok: sparse damage, fragmented repaint, draw_on and overlapping frame/content")
    print("ok: nested dialog focus, Tab, Shift+Tab, Space, Enter and Close")
    print("ok: guest proportional metrics/clipping, maximize/restore, snapping, minimize/raise, title repaint")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
