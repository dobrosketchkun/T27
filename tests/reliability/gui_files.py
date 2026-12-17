from pathlib import Path
import subprocess

from run import do, guest_test


def batches():
    tas = do.tas_module()
    import mkimage
    _, paths = do.program_sources("sw/app/files")
    sources = [(p.as_posix(), p.read_text(encoding="utf-8").replace("func main()", "func original_main()"))
               for p in paths if p.suffix == ".t27"]
    # Synchronize the test with a real scan poll. Leave event consumption,
    # Escape handling, cleanup and the retry in the production code.
    poll = "let what = ui_event_within(0)"
    assert sum(text.count(poll) for name, text in sources if name.endswith("/browse.t27")) == 1
    sources = [(name, text.replace(poll, "wait_for_scan_input()\n    " + poll)
                if name.endswith("/browse.t27") else text) for name, text in sources]
    fixture = Path(__file__).with_name("files_batch.t27")
    sources.append((fixture.as_posix(), fixture.read_text(encoding="utf-8")))
    assembly = do.tcomp_module().compile_sources(sources)
    asm, memory = tas.assemble_sources([("files_batch.tasm", assembly)] +
        [(p.as_posix(), p.read_text()) for p in paths if p.suffix == ".tasm"],
        origin=tas.generated.isa.PROGRAM_BASE)
    programs = [("session", tas.to_texe(memory, asm.entry()))]
    for name in ("cp", "rm"):
        programs.append((name, do.build_texe("sw/user/" + name)[1]))
    disk = do.BUILD / "files-batch.timg"
    after = do.BUILD / "files-batch-after.timg"
    # guest_test builds the kernel immediately before this run.
    wide = {f"item-{i:03}": ("file", mkimage._words([42] * (i + 1)), False)
            for i in reversed(range(270))}
    wide["folder"] = ("dir", {})
    large = {f"file-{i:04}": ("file", b"", False) for i in range(2187)}
    # Keep the scan workload out of the root sidebar's copy benchmark.
    rom = do.build_rom()
    for phase in ("reading", "sorting"):
        folders = {"large": ("dir", large)}
        if phase == "sorting":
            folders["sorting"] = ("file", b"", False)
        tree = mkimage._system_tree(programs, do.system_files(),
                                    {"wide": ("dir", wide), "fixture": ("dir", folders)})
        disk.write_bytes(mkimage.build_tree((do.BUILD / "kernel.texe").read_bytes(), tree))
        # Allow ample time to reach either phase before delivering Escape.
        subprocess.run([str(do.FAST_GUI), "--rom", str(rom), "--disk", str(disk),
                        "--disk-out", str(after), "--frames", "1100", "--mouse", ""],
                       input=b"\0" * 70 + b"\x1b", check=True, timeout=180)
        tree = mkimage.read_tree(after.read_bytes())
        scan = tree["scan-results"][1]
        interrupted, loaded, probing = (mkimage._word_at(scan, i) for i in range(3))
        assert 0 <= probing < 500, probing
        assert loaded == 2187, (phase, interrupted, loaded)
        if phase == "reading":
            assert 0 < interrupted < loaded, interrupted
        else:
            assert interrupted == -1, interrupted
        print(f"ok: cancelled while {phase}, restored focus and retried {loaded} entries")
    print(f"ok: sidebar with large collapsed folder in {probing} guest ms")
    timings = tree["listing-times"][1]
    listing, sorting, refresh = (mkimage._word_at(timings, i) for i in range(3))
    print(f"271 entries: list {listing}, reverse sort {sorting}, filtered refresh {refresh} guest ms")
    target = tree["target"][1]
    assert do._guest_text(tree["stale"][1], "a") == "replacement"
    assert set(target) == {"item"}, target.keys()
    assert target["item"][1] == tree["source"][1]["item"][1]
    report = tree["report"][1]
    elapsed = mkimage._word_at(report, 0)
    assert mkimage._word_at(report, 1) == 9000
    assert 0 < elapsed < 900, elapsed
    print(f"ok: large folder, filtering, sorting, cancel, retry, recursive copy/delete, "
          f"9000 words in {elapsed} guest ms")


if __name__ == "__main__":
    result = guest_test("sw/app/files", "main.t27", "gui_files", "GUI file workflow checks passed",
                        programs=("archive",))
    if result == 0:
        batches()
    raise SystemExit(result)
