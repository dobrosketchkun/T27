"""User-reported desktop failures: Chat launch, save formats and off-screen windows."""
from pathlib import Path
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run(image=None):
    do.require_conda_env()
    do.BUILD.mkdir(parents=True, exist_ok=True)
    if image is None:
        do.cargo_build_fast()
        image, _ = do.assemble("sw/kernel")
    do.tas_module()
    import mkimage
    from PIL import Image
    from ui_reader import locate

    def launch(name, keys, mouse="", source=None, extra=(), frames=900):
        shot = do.BUILD / (name + ".ppm")
        disk = do.BUILD / (name + ".timg")
        result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()),
            "--disk", str(source or image), "--disk-out", str(disk),
            "--frames", str(frames), "--mouse", do.desktop_mouse(mouse),
            "--screenshot", str(shot), *extra], input=do.desktop_keys(keys).encode(),
            capture_output=True, timeout=180)
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        Image.open(shot).save(shot.with_suffix(".png"))
        return shot, mkimage.read_tree(disk.read_bytes())

    shot, _ = launch("chat-offline", "runapp /system/chat\n")
    assert locate(shot, "Local network chat", style=2)
    assert locate(shot, "Offline: start simulators with --net and --net-peer; reopen Chat")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    shot, _ = launch("chat-online", "runapp /system/chat\n" + "\0" * 180 + "hello\n",
                     extra=("--net", str(port)))
    assert locate(shot, "you: hello")
    print("ok: Chat opens offline and launcher grants working network access", flush=True)

    shot, _ = launch("paint-format", "paint\n" + "\0" * 180 + "\x13")
    assert locate(shot, "PNG image (.png); extension added if omitted")
    # Open Image > Canvas size by keyboard. Each Tab advances exactly once,
    # first to height, then to OK. Check the saved dimensions as well as the name.
    pause = "\0" * 15
    resize = "paint\n" + "\0" * 180 + pause.join(["\t", "\t", "\t", "\r", "\x1b[B", "\r"])
    maximize = f"\x1b[{do.tas_module().generated.isa.KEY_F10};3u"
    shot, _ = launch("paint-dialog-maximized", resize + pause + maximize)
    assert locate(shot, "how big a canvas", [490, 290, 300, 150])
    dimensions = pause.join(["\x1b[97;5u321", "\t", "\x1b[97;5u234", "\t", "\r"])
    keys = resize + pause + dimensions + "\0" * 60 + "\x13" + "\0" * 180 + "/workspace/picture\n"
    shot, tree = launch("paint-extension", keys, frames=1450)
    data = tree["workspace"][1]["picture.png"][1]
    assert [mkimage._word_at(data, i) for i in range(8)] == list(b"\x89PNG\r\n\x1a\n")
    size = bytes(mkimage._word_at(data, i) for i in range(16, 24))
    assert (int.from_bytes(size[:4], "big"), int.from_bytes(size[4:], "big")) == (321, 234), size
    print("ok: Paint keyboard resize, PNG format, dimensions and extension", flush=True)

    tas = do.tas_module()
    _, paths = do.program_sources("sw/app/calc")
    sources = [(p.as_posix(), p.read_text(encoding="utf-8").replace("func main()", "func unused_main()"))
               for p in paths if p.suffix == ".t27"]
    fixture = Path(__file__).with_name("gui_offscreen.t27")
    sources.append((fixture.as_posix(), fixture.read_text(encoding="utf-8")))
    assembly = do.BUILD / "offscreen.tasm"
    assembly.write_text(do.tcomp_module().compile_sources(sources), encoding="utf-8")
    asm, memory = tas.assemble_files([assembly] + [p for p in paths if p.suffix == ".tasm"], origin=tas.generated.isa.PROGRAM_BASE)
    source = do.BUILD / "offscreen-input.timg"
    source.write_bytes(mkimage.install(image.read_bytes(), "offscreen", tas.to_texe(memory, asm.entry()), True))
    for name, end in [("left", (50, 135)), ("right", (1200, 135)), ("bottom", (220, 718))]:
        mouse = ["220,135,-"] * 240 + ["220,135,l"] * 8
        mouse += [f"{end[0]},{end[1]},l"] * 30 + [f"{end[0]},{end[1]},-"] * 60
        shot, tree = launch("offscreen-" + name, "/apps/offscreen\n", ";".join(mouse), source)
        state = tree["window-state"][1]
        x, y, w, h = [mkimage._word_at(state, i) for i in range(4)]
        assert (x < 0 if name == "left" else x + w > 1280 if name == "right" else y + h > 720), (name, x, y, w, h)
        assert (w, h) == (400, 240)
        px, py = max(0, x), max(48, y)
        if py < 720:
            actual = Image.open(shot).getpixel((px + 4, min(719, py + 4)))
            assert max(abs(a-b) for a,b in zip(actual, (200,40,40))) <= 12, (name, actual)
        assert locate(shot, "Applications", [0, 0, 1280, 48])
    print("ok: windows drag beyond left/right/bottom edges without changing size or corrupting the panel", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
