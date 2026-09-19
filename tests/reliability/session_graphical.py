"""Restart the real panel around an editor, then reboot the persisted workspace."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    tas = do.tas_module()
    _, paths = do.program_sources("sw/user/sessionctl")
    sources = [(p.as_posix(), p.read_text().replace("func main()", "func original_main()"))
               for p in paths if p.suffix == ".t27"]
    fixture = Path(__file__).with_suffix(".t27")
    sources.append((fixture.as_posix(), fixture.read_text()))
    assembly = do.tcomp_module().compile_sources(sources)
    asm, memory = tas.assemble_sources([("sessioncheck.tasm", assembly)] +
        [(p.as_posix(), p.read_text()) for p in paths if p.suffix == ".tasm"], origin=tas.generated.isa.PROGRAM_BASE)
    image, _ = do.assemble("sw/kernel")
    import mkimage
    disk = do.BUILD / "session-graphical.timg"
    after = do.BUILD / "session-graphical-after.timg"
    rebooted = do.BUILD / "session-graphical-reboot.timg"
    disk.write_bytes(mkimage.install(image.read_bytes(), "sessioncheck", tas.to_texe(memory, asm.entry()), True))
    command = [str(do.FAST_GUI), "--rom", str(do.build_rom()), "--disk", str(disk),
               "--disk-out", str(after), "--frames", "790", "--mouse", ""]
    result = subprocess.run(command, input=do.desktop_keys("sessioncheck\n" + "\0" * 360 + "X\x13").encode(), capture_output=True, timeout=150)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    tree = mkimage.read_tree(after.read_bytes())
    assert do._guest_text(tree, "session-tested") == "ok", tree.keys()
    assert do._guest_text(tree, "session-note") == "Xseed"
    assert "180 170 700 420 3 0 docopen" in do._guest_text(tree["settings"][1], "workspace")
    command[command.index(str(disk))] = str(after)
    command[command.index(str(after), command.index("--disk-out"))] = str(rebooted)
    command[command.index("--frames") + 1] = "1100"
    keys = "\0" * 360 + "Y\x13" + "\0" * 80 + do.desktop_keys("sessioncheck\n")
    result = subprocess.run(command, input=keys.encode(), capture_output=True, timeout=150)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    restored = mkimage.read_tree(rebooted.read_bytes())
    assert do._guest_text(restored, "session-note") == "YXseed"
    assert do._guest_text(restored, "geometry-tested") == "ok"
    assert mkimage._word_at(restored["settings"][1]["desktop"][1], 0) == 3
    print("ok: panel restart preserves editor; reboot restores document, normal geometry, snap state and shared settings")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
