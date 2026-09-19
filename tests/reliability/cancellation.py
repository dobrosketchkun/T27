"""Drive actual terminal Ctrl+C and verify pipeline teardown on the guest disk."""
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    do.cargo_build_fast()
    disk, _ = do.assemble("sw/kernel")
    after = do.BUILD / "cancel-after.timg"
    # Both cats block with live pipe endpoints. Escapes provide frame spacing
    # before a real Control modifier event is delivered to the terminal.
    script = "cat | cat\n" + "\x1b" * 80 + "\x03echo resumed > /cancelled\nps > /after-cancel\nexit\n"
    result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()),
        "--disk", str(disk), "--disk-out", str(after), "--frames", "490", "--mouse", ""],
        input=do.desktop_keys(script).encode(), capture_output=True, timeout=180)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    import mkimage
    tree = mkimage.read_tree(after.read_bytes())
    assert do._guest_text(tree, "cancelled") == "resumed\n", tree.keys()
    assert "cat" not in do._guest_text(tree, "after-cancel"), do._guest_text(tree, "after-cancel")
    print("ok: terminal Ctrl+C cancels a pipeline and returns a usable prompt")
    # Create two dirty buffers, switch back, and inspect both the actual UI and
    # recovery files. Control+B is the serial-script equivalent of Ctrl+Tab.
    recovered = do.BUILD / "editor-buffers-after.timg"
    shot = do.BUILD / "editor-buffers.ppm"
    tas = do.tas_module()
    asm, memory = tas.assemble_sources([("pressure.tasm", "_start: j _start\n")], origin=tas.generated.isa.PROGRAM_BASE)
    pressured = do.BUILD / "editor-pressure.timg"
    pressured.write_bytes(mkimage.install(disk.read_bytes(), "pressure", tas.to_texe(memory, asm.entry()), True))
    script = "pressure &\nwrite\n" + "\x1b" * 80 + "first\x0esecond\x02"
    result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()),
        "--disk", str(pressured), "--disk-out", str(recovered), "--frames", "740", "--mouse", "",
        "--screenshot", str(shot)], input=do.desktop_keys(script).encode(), capture_output=True, timeout=180)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    from tfont.reader import read
    origin = do.window_origin(2)
    actual = "\n".join(read(shot, ROOT / "sw/font/screen.tfont",
        at=(origin[0] + 14, origin[1] + 52), size=(5, 1)))
    assert actual == "first", actual
    tree = mkimage.read_tree(recovered.read_bytes())
    recovery = tree["recovery"][1]
    contents = {do._guest_text(recovery, name) for name in recovery}
    assert {"first", "second"} <= contents, contents
    second = next(name for name in recovery if do._guest_text(recovery, name) == "second")
    output, _ = do._guest_run(recovered.read_bytes(), f"cat /recovery/{second}\nexit\n", "editor-recovery-reboot")
    assert "second" in output, output
    print("ok: graphical buffers stay responsive under CPU pressure; unsaved checkpoints survive reboot")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
