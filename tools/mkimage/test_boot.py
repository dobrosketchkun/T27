"""Exercise the interactive build cache on an isolated, tiny source tree."""

from pathlib import Path
import sys

import pytest
import mkimage
from tas.generated import isa

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import do


def test_panel_times():
    from bench_boot import panel_times

    lines = [(0.1, b"t27-gui: first guest frame in 10 us\n"),
             (0.2, b"present us=100 cells=0000000000000000\n"),
             (0.3, b"present us=200 cells=abcdef0123456789\r\n"),
             (0.4, b"present us=300 cells=abcdef0123456789\n"),
             (0.5, b"present us=400 cells=incomplete")]
    assert panel_times(lines) == (0.3, 200)
    with pytest.raises(RuntimeError, match="missing desktop"):
        panel_times(lines[:1])


def test_incremental_boot(tmp_path, monkeypatch):
    monkeypatch.setenv("T27_JOBS", "1")
    monkeypatch.setattr(do, "BUILD", tmp_path)
    monkeypatch.setattr(do, "build_rom", lambda: tmp_path / "rom.bin")
    monkeypatch.setattr(do, "system_files", lambda: [])
    targets = [tmp_path / name for name in ("one", "two")]
    monkeypatch.setattr(do, "program_dirs", lambda: targets)
    shared = tmp_path / "shared.t27"
    shared.write_bytes(b"runtime")
    for target in targets:
        target.write_bytes(b"program")

    def sources(target):
        path = Path(target)
        return path.name, [shared, path] if path in targets else [shared]

    calls = []

    def compile_target(path):
        name = path.name
        calls.append(name)
        data = bytes(isa.TEXE_HEADER_TRYTES * 2) + mkimage._words([1, 2, 3])
        (tmp_path / f"{name}.texe").write_bytes(data)
        if path == do.KERNEL:
            for suffix in ("tsym", "tline"):
                (tmp_path / f"kernel.{suffix}").write_bytes(b"map")
        return name, 0, {"language_s": 1, "assembly_s": 2}

    monkeypatch.setattr(do, "program_sources", sources)
    monkeypatch.setattr(do, "_boot_compile", compile_target)

    def boot(expected, action):
        stats = {}
        calls.clear()
        do.prepare_boot(False, stats)
        assert sorted(calls) == sorted(expected)
        assert set(stats["compiled"]) == set(expected)
        assert stats["phases"] == {name: {"language_s": 1, "assembly_s": 2} for name in expected}
        assert stats["install"] == action

    all_names = ["kernel", "one", "two"]
    boot(all_names, "fresh")
    # The bytes verified on a cache hit are the ones used for installation.
    reads = []
    read_bytes = Path.read_bytes

    def tracked_read(path):
        if path.suffix == ".texe" or path == shared:
            reads.append(path)
        return read_bytes(path)

    with monkeypatch.context() as patch:
        patch.setenv("T27_JOBS", "4")
        patch.setattr(Path, "read_bytes", tracked_read)
        boot([], "unchanged")
    assert reads.count(shared) == 1
    assert sorted(p.name for p in reads if p.suffix == ".texe") == [
        "kernel.texe", "one.texe", "two.texe"
    ]
    targets[0].write_bytes(b"edited")
    boot(["one"], "unchanged")  # the fixture emits identical binaries
    (tmp_path / "two.texe").write_bytes(b"broken")
    boot(["two"], "unchanged")
    (tmp_path / "kernel.tline").unlink()
    boot(["kernel"], "unchanged")
    shared.write_bytes(b"runtime v2")
    boot(all_names, "unchanged")
    disk = tmp_path / "disk.timg"
    payload = mkimage._words([65, 66])
    disk.write_bytes(mkimage.install(disk.read_bytes(), "note", payload, False))
    boot([], "unchanged")
    assert mkimage.read_tree(disk.read_bytes())[mkimage.ADDED][1]["note"][1] == payload
    monkeypatch.setattr(do, "system_files", lambda: [("new", payload)])
    boot([], "reinstall")
    assert mkimage.read_tree(disk.read_bytes())[mkimage.SYSTEM][1]["new"][1] == payload
    before = disk.read_bytes()
    (tmp_path / "boot.json").write_bytes(b"{")
    def fail(*args):
        raise mkimage.ImageError("interrupted")
    monkeypatch.setattr(mkimage, "reinstall", fail)
    with pytest.raises(SystemExit, match="interrupted"):
        do.prepare_boot(False, {})
    assert disk.read_bytes() == before
