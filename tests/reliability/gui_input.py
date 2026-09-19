"""Input backpressure through the real keyboard device and guest queues."""
from pathlib import Path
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
    tas = do.tas_module()
    import mkimage
    _, paths = do.program_sources("sw/app/calc")
    sources = [(p.as_posix(), p.read_text(encoding="utf-8").replace("func main()", "func unused_main()"))
               for p in paths if p.suffix == ".t27"]
    fixture = Path(__file__).with_suffix(".t27")
    sources.append((fixture.as_posix(), fixture.read_text(encoding="utf-8")))
    assembly = do.BUILD / "input-probe.tasm"
    assembly.write_text(do.tcomp_module().compile_sources(sources), encoding="utf-8")
    asm, memory = tas.assemble_files([assembly] + [p for p in paths if p.suffix == ".tasm"], origin=tas.generated.isa.PROGRAM_BASE)
    disk = do.BUILD / "input-probe.timg"
    disk.write_bytes(mkimage.install(image.read_bytes(), "input-probe", tas.to_texe(memory, asm.entry()), True))
    repeat = "\x1b[10;1;1u"
    release = "\x1b[10;1;-1u"
    for name, mode, ending, expected in [
        ("held", "repeat", "", [4, 1, 0, 0, 1]),
        ("released", "repeat", release, [4, 0, 0, 0, 1]),
        ("busy", "busy", release + f"\x1b[{tas.generated.isa.KEY_F4};3u", [0, 0, 0, 1, 1]),
        ("console-held", "console", "", [4, 1, 0, 0, 1]),
        ("console-released", "console", release, [4, 0, 0, 0, 1]),
    ]:
        # The consumer sleeps for 5 guest seconds. Input continues during that
        # pause, then a fresh f verifies that input resumes after it.
        keys = f"/apps/input-probe {mode}\n" + "\0" * 200 + "s" + "\0" * 10
        keys += "aa" + repeat * 100 + ending + "bb" + "\0" * 900 + "f"
        mouse = ["300,280,-"] * 1300
        if mode == "busy":
            for i in range(260, 340, 10):
                mouse[i] = "300,280,l"
                mouse[i+1] = "300,280,-"
                mouse[i+2] = "300,280,-,-1"
        after = do.BUILD / (name + ".timg")
        result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()),
            "--disk", str(disk), "--disk-out", str(after), "--frames", "1600",
            "--mouse", do.desktop_mouse(";".join(mouse)), "--screenshot", str(do.BUILD / (name + ".ppm"))],
            input=do.desktop_keys(keys).encode(), capture_output=True, timeout=180)
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        tree = mkimage.read_tree(after.read_bytes())
        data = tree["input-result"][1]
        actual = [mkimage._word_at(data, i) for i in range(5)]
        assert actual == expected, (name, actual, expected)
        print("ok: input", name, actual, flush=True)
    # Actual Write: stopping a held Enter must not keep changing the document.
    keys = "write /workspace/repeats.txt\n" + "\0" * 200 + "\n" + repeat * 300 + release
    keys += "\0" * 100 + "\x13" + "\0" * 400 + "\x13"
    documents = []
    for frames in [1000, 1700]:
        after = do.BUILD / f"write-repeat-{frames}.timg"
        result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()),
            "--disk", str(image), "--disk-out", str(after), "--frames", str(frames),
            "--screenshot", str(do.BUILD / f"write-repeat-{frames}.ppm")],
            input=do.desktop_keys(keys).encode(), capture_output=True, timeout=180)
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        documents.append(do._guest_text(mkimage.read_tree(after.read_bytes())["workspace"][1], "repeats.txt"))
    assert documents[0] and documents[0] == documents[1], [len(d) for d in documents]
    assert set(documents[0]) == {"\n"}
    print("ok: Write stops at", len(documents[0]), "newlines after Enter release", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
