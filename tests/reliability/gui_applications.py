"""Rendered workflows for document transport, utilities, context help and viewing."""
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def archive_window():
    tas = do.tas_module()
    import mkimage
    _, paths = do.program_sources("sw/app/archives")
    sources = [(p.as_posix(), p.read_text(encoding="utf-8").replace("func main()", "func original_main()"))
               for p in paths if p.suffix == ".t27"]
    fixture = Path(__file__).with_name("archive_window.t27")
    sources.append((fixture.as_posix(), fixture.read_text(encoding="utf-8")))
    code = do.tcomp_module().compile_sources(sources)
    asm, memory = tas.assemble_sources([("archive-window.tasm", code)] +
        [(p.as_posix(), p.read_text()) for p in paths if p.suffix == ".tasm"],
        origin=tas.generated.isa.PROGRAM_BASE)

    def archive(count):
        words = list(map(ord, "T27AR1"))
        for i in range(count):
            name = f"entry-{1000 + i}-abcdefghijklmnopqrstuvwxyz.txt"
            words.extend([tas.generated.isa.KIND_FILE, len(name), 0, 4, *map(ord, name)])
        words.append(0)
        checksum = 0
        for word in words:
            checksum = (checksum * 257 + word) % 1_000_000_007
        return ("file", mkimage._words(words + [checksum]), False)

    programs = [("session", tas.to_texe(memory, asm.entry())), ("archive", do.build_texe("sw/user/archive")[1])]
    files = {"small.t27ar": archive(1), "sample.t27ar": archive(128), "wide.t27ar": archive(751),
             "broken.t27ar": ("file", mkimage._words([0] * 6), False)}
    tree = mkimage._system_tree(programs, do.system_files(), files)
    disk = do.BUILD / "archive-window.timg"
    after = do.BUILD / "archive-window-after.timg"
    disk.write_bytes(mkimage.build_tree(do.build_texe("sw/kernel")[1], tree))
    result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()), "--disk", str(disk),
        "--disk-out", str(after), "--frames", "650", "--mouse", ""],
        input=b"\0" * 55 + b"\x1b", capture_output=True, timeout=180)
    assert result.returncode == 0, result.stderr
    tree = mkimage.read_tree(after.read_bytes())
    report = tree["archive-result"][1]
    code, elapsed, rows = [mkimage._word_at(report, i) for i in range(3)]
    assert code == 0 and rows == 751, (code, elapsed, rows)
    assert not any(name.startswith(".archive-log-") for name in tree)
    print(f"ok: archive cancellation, retry, errors, late cancel, {rows} entries, 128 in {elapsed} guest ms", flush=True)


def run(image=None):
    do.require_conda_env()
    if image is None:
        do.cargo_build_fast()
        image, _ = do.assemble("sw/kernel")
    do.tas_module()
    import mkimage
    from PIL import Image
    from ui_reader import locate
    from tas.generated import isa
    def launch(name, script, frames=1400, mouse=""):
        shot = do.BUILD / (name + ".ppm")
        after = shot.with_suffix(".timg")
        result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()),
            "--disk", str(image), "--disk-out", str(after), "--frames", str(frames),
            "--mouse", do.desktop_mouse(mouse) if mouse else "", "--screenshot", str(shot)],
            input=do.desktop_keys(script).encode(), capture_output=True, timeout=200)
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        Image.open(shot).save(shot.with_suffix(".png"))
        return shot, mkimage.read_tree(after.read_bytes())
    pause = "\0" * 100
    script = "write /workspace/source\n" + pause + "Clipboard survives" + "\x01\x03\x13"
    script += pause + "\x0f" + pause + "/workspace/source\n" + pause + "\x0e" + pause + "\x16"
    script += pause + "\x13" + pause + "/workspace/pasted\n" + pause
    shot, tree = launch("gui-picker-clipboard", script, 1900)
    assert do._guest_text(tree["workspace"][1], "source") == "Clipboard survives"
    assert do._guest_text(tree["workspace"][1], "pasted.txt") == "Clipboard survives"
    assert locate(shot, "Recover...") and locate(shot, "Edit") and locate(shot, "View")
    print("ok: picker transport preserves clipboard across open and save", flush=True)
    shot, tree = launch("gui-calc-launcher", "runapp /system/calc\n" + pause + "sqrt(2)\n" + pause, 750)
    assert locate(shot, "1.414", style=2)
    shot, tree = launch("gui-help-context", "runapp /system/calc\n" + pause + f"\x1b[{isa.KEY_F1};1u" + pause, 900)
    assert locate(shot, "Desktop guide", style=2)
    assert locate(shot, "Calculator: enter an expression and press Enter.")
    print("ok: confined calculator and contextual Help", flush=True)
    shot, tree = launch("gui-view-fit", "view /system/testcard.png\n" + pause, 700)
    assert locate(shot, "Properties") and locate(shot, "160 x 120 pixels | 100% | testcard.png")
    shot, tree = launch("gui-view-rotate", "view /system/testcard.png\n" + pause + "r", 700)
    # Clockwise rotation moves the top-left red strip to the top-right quadrant.
    pixels = Image.open(shot)
    assert max(abs(a-b) for a,b in zip(pixels.getpixel((570, 350)), (200, 40, 40))) <= 12
    print("ok: native image fit and clockwise rotation", flush=True)
    # Supersede several unfinished passes, ending at 200% rotated left.
    # Check the whole crop so a stale strip or a skipped final row fails.
    shot, _ = launch("gui-view-burst", "view /system/testcard.png\n" + pause + "+++rr--r", 710)
    assert locate(shot, "160 x 120 pixels | 200% | testcard.png")
    from PIL import ImageChops
    with Image.open(ROOT / "sw/pictures/testcard.png") as card:
        expected = card.convert("RGB").transpose(Image.Transpose.ROTATE_90)
        expected = expected.resize((240, 320), Image.Resampling.NEAREST)
    actual = Image.open(shot).crop((410, 250, 650, 570))
    assert all(hi <= 2 for lo, hi in ImageChops.difference(actual, expected).getextrema())
    print("ok: rapid zoom and rotation replace pending strips", flush=True)
    # Page Down wraps to the much larger tall.png. Check the in-progress
    # label before cancelling, then navigate the other way to exercise JPEG.
    delay = "\0" * 120
    opening = "view /system/testcard.png\n" + delay
    # The terminal shortcut takes 140 frames. Page Down takes one. Check
    # the frame immediately before the scripted Escape reaches the decoder.
    decoding = "\0" * 45
    browse = opening + f"\x1b[{isa.KEY_PAGE_DOWN};1u" + decoding
    shot, _ = launch("gui-view-progress", browse, 140 + len(opening) + 1 + len(decoding))
    assert locate(shot, "Decoding PNG rows") and locate(shot, "Esc to cancel")
    cancel = browse + "\x1b" + delay
    shot, _ = launch("gui-view-cancel", cancel + "r", 700)
    assert locate(shot, "160 x 120 pixels | 100% | testcard.png")
    assert max(abs(a-b) for a,b in zip(Image.open(shot).getpixel((570, 350)), (200, 40, 40))) <= 12
    shot, _ = launch("gui-view-retry", cancel + f"\x1b[{isa.KEY_PAGE_UP};1u", 880)
    assert locate(shot, "testcard.jpg")
    print("ok: PNG progress, cancellation, rotation of retained pixels and JPEG retry", flush=True)
    script = "mkdir /workspace/project\necho important > /workspace/project/note\narchives\n" + pause
    script += "/workspace/backup.t27ar\t\t/workspace/project\t\t\r" + pause * 2
    # Back from Create through Inspect to the folder field; extraction uses a new folder.
    script += "\x1b[9;2u" + "\x1b[9;2u" + "\x01/workspace/restored\t\t\t\r" + pause * 2
    shot, tree = launch("gui-archive-roundtrip", script, 1700)
    assert "backup.t27ar" in tree["workspace"][1]
    assert do._guest_text(tree["workspace"][1]["restored"][1], "note") == "important\n"
    print("ok: graphical archive create and extraction", flush=True)
    archive_window()
    # Open a selected document through Files and the real delegation broker.
    script = "echo original > /workspace/delegated\nfiles /workspace\n" + "\0" * 350 + "\x01updated\x13"
    mouse = ";".join(["400,303,-"] * 220 + ["400,303,l", "400,303,-"] + ["400,303,-"] * 4 + ["400,303,l", "400,303,-"])
    shot, tree = launch("gui-files-document", script, 1100, mouse)
    assert do._guest_text(tree["workspace"][1], "delegated") == "updated"
    print("ok: Files -> delegated Write -> atomic save", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
