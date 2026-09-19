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
    result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()), "--disk", str(disk),
        "--disk-out", str(after), "--frames", "180", "--mouse", "", "--screenshot", str(shot)],
        input=b"", capture_output=True, timeout=120)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    tree = mkimage.read_tree(after.read_bytes())
    assert do._guest_text(tree, "gui-tested") == "ok", result.stdout.decode(errors="replace")
    width, height, pixels = do.read_ppm(shot)
    assert (width, height) == (1280, 720)
    # First surface starts at (24,60); title updates must leave its pixels intact.
    offset = ((60 + 80) * width + 24 + 50) * 3
    assert max(abs(a-b) for a,b in zip(pixels[offset:offset+3], (51,102,153))) <= 2
    print("ok: guest proportional metrics/clipping, maximize/restore, snapping, minimize/raise, title repaint")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
