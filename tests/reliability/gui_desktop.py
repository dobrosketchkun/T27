"""Real panel overflow, notification delivery, and failed-session recovery."""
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
    tas = do.tas_module()
    import mkimage
    from ui_reader import locate
    _, paths = do.program_sources("sw/user/sessionctl")
    sources = [(p.as_posix(), p.read_text().replace("func main()", "func original_main()"))
               for p in paths if p.suffix == ".t27"]
    fixture = Path(__file__).with_suffix(".t27")
    sources.append((fixture.as_posix(), fixture.read_text()))
    assembly = do.tcomp_module().compile_sources(sources)
    asm, memory = tas.assemble_sources([("desktopcheck.tasm", assembly)] +
        [(p.as_posix(), p.read_text()) for p in paths if p.suffix == ".tasm"], origin=tas.generated.isa.PROGRAM_BASE)
    disk = do.BUILD / "desktopcheck.timg"
    disk.write_bytes(mkimage.install(image.read_bytes(), "desktopcheck", tas.to_texe(memory, asm.entry()), True))

    def launch(name, source, keys, frames, mouse="", epoch="0"):
        shot = do.BUILD / (name + ".ppm")
        after = do.BUILD / (name + ".timg")
        result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()), "--disk", str(source),
            "--disk-out", str(after), "--frames", str(frames), "--time", epoch, "--mouse", mouse, "--screenshot", str(shot)],
            input=keys.encode(), capture_output=True, timeout=180)
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        return shot, mkimage.read_tree(after.read_bytes())

    keys = do.desktop_keys("desktopcheck\n")
    shot, _ = launch("desktop-notice", disk, keys, 330)
    assert locate(shot, "Desktop check ready", [380, 0, 810, 48])
    # Dismiss the notice, page to the remaining tasks, restore minimized H.
    steps = ["1200,700,-"] * 350
    for x in [650, 942, 748]:
        steps += [f"{x},24,l"] * 6 + [f"{x},24,-"] * 6 + ["1200,700,-"] * 35
    shot, tree = launch("desktop-overflow", disk, keys, 650, ";".join(steps))
    assert do._guest_text(tree, "overflow-tested") == "ok", list(tree)
    assert locate(shot, "More", [380, 0, 810, 48])

    # Show Desktop preserves an already minimized window, restores the others,
    # and task clicks minimize/restore the focused window. The bell recalls the
    # announcement after it was dismissed, with a fixed real-world date/time.
    steps = ["1200,700,-"] * 350
    for x in [650, 1068, 1068, 942, 748, 748, 748, 1028]:
        steps += [f"{x},24,l"] * 6 + [f"{x},24,-"] * 6 + ["1200,700,-"] * 60
    shot, tree = launch("desktop-shell", disk, keys, 950, ";".join(steps), "1789821240")
    for marker in ["desktop-hidden", "desktop-restored", "task-minimized", "task-restored"]:
        assert do._guest_text(tree, marker) == "ok", (marker, list(tree))
    assert locate(shot, "Desktop check ready", [372, 0, 628, 48])
    assert locate(shot, "12:34 UTC", [1135, 0, 145, 24])
    assert locate(shot, "2026-09-19", [1135, 24, 145, 24])

    # A session which dies before registration must leave a working shell.
    broken = do.BUILD / "desktop-broken.timg"
    asm, memory = tas.assemble_sources([("broken.tasm", "_start: li a0, 1\ntrap SYS_EXIT\n")], origin=tas.generated.isa.PROGRAM_BASE)
    broken.write_bytes(mkimage.install(image.read_bytes(), "session", tas.to_texe(memory, asm.entry()), True))
    shot, tree = launch("desktop-recovery", broken, "\0" * 100 + "echo rescued > /rescued\n", 300)
    assert locate(shot, "Desktop recovery", [0, 0, 1280, 140])
    # Shell redirection is buffered until sync/exit. Close the recovery shell
    # normally before asserting persisted output, just as the cancellation test.
    _, tree = launch("desktop-recovery-saved", broken,
                     "\0" * 100 + "echo rescued > /rescued\nexit\n", 300)
    assert do._guest_text(tree, "rescued") == "rescued\n", list(tree)
    print("ok: notification recall, show desktop, task minimize/restore, dated UTC clock, overflow and recovery")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
