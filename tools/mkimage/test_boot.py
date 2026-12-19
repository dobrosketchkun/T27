"""Exercise the interactive build cache on an isolated, tiny source tree."""

from pathlib import Path
import sys
from threading import Event

import pytest
import mkimage
from tas.generated import isa

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import do


@pytest.mark.parametrize("screen", [False, True])
def test_boot_overlaps_native_build_and_image(monkeypatch, tmp_path, screen):
    compiling, preparing, finished = Event(), Event(), Event()

    def build(*args):
        assert args == ("build", "--quiet", "--release")
        compiling.set()
        assert preparing.wait(5)
        finished.set()
        return 0

    def prepare(fresh, stats):
        assert fresh
        preparing.set()
        assert compiling.wait(5)
        return ["--disk", str(tmp_path / "disk.timg"), "--symbols", "kernel.tsym"]

    def launch(args):
        assert finished.is_set()
        assert args[0] == str(do.FAST_GUI if screen else do.FAST_CLI)
        assert ("--symbols" in args) == (not screen)
        assert args[-1] == "--stats"
        return 7

    monkeypatch.setattr(do, "BUILD", tmp_path)
    monkeypatch.setattr(do, "cargo", build)
    monkeypatch.setattr(do, "prepare_boot", prepare)
    monkeypatch.setattr(do.subprocess, "call", launch)
    flags = ["--screen"] if screen else []
    assert do.cmd_boot(flags + ["--fresh", "--", "--stats"]) == 7
    monkeypatch.setattr(do, "cargo", lambda *args: 1)
    with pytest.raises(SystemExit, match="cargo build"):
        do.cmd_boot(flags + ["--fresh"])
    monkeypatch.setattr(do, "cargo", build)

    def failed_image(fresh, stats):
        raise SystemExit("broken image")

    monkeypatch.setattr(do, "prepare_boot", failed_image)
    with pytest.raises(SystemExit, match="broken image"):
        do.cmd_boot(flags)


def test_panel_times():
    from bench_boot import panel_times

    lines = [(0.1, b"t27-gui: first guest frame in 10 us\n"),
             (0.2, b"present us=100 cells=0000000000000000\n"),
             (0.3, b"present us=200 cells=abcdef0123456789 ns=50000\r\n"),
             (0.4, b"present us=300 cells=abcdef0123456789\n"),
             (0.5, b"present us=400 cells=incomplete")]
    assert panel_times(lines) == (0.3, 200)
    with pytest.raises(RuntimeError, match="missing desktop"):
        panel_times(lines[:1])


def test_presented_delays(monkeypatch):
    monkeypatch.syspath_prepend(str(do.ROOT / "tests/reliability"))
    import responsiveness as latency
    import ui_reader

    monkeypatch.setattr(latency, "TEXT", "AB")
    monkeypatch.setattr(ui_reader, "locate", lambda *args, **kwargs: latency.ORIGIN)
    trace = """flush start_us=0 end_us=1
flush start_us=2 end_us=3 bytes=1 write_start_us=2 sync_start_us=2 sync_end_us=3
flush start_us=4 end_us=5 bytes=1 write_start_us=4 sync_start_us=4 sync_end_us=5
input key=65 frame=1 ns=1000000 us=6
present us=106 cells=aaaaaaaaaaaaaaaa0000000000000000 ns=2250000
input key=66 frame=2 ns=3000000 us=120
flush start_us=130 end_us=150 bytes=1 write_start_us=130 sync_start_us=140 sync_end_us=150
flush start_us=151 end_us=152 bytes=1 write_start_us=151 sync_start_us=151 sync_end_us=152
present us=320 cells=aaaaaaaaaaaaaaaabbbbbbbbbbbbbbbb ns=3500000"""
    host, blocked, totals, visible = latency.presented_delays(trace, None)
    assert host == [0.1, 0.2]
    assert visible == [1.25, 0.5]
    assert totals["keys_during_replay"] == 1
    assert blocked["flush"] == [0, 0.021]
    title_only = "present us=10 cells=00000000000000000000000000000000 ns=1100000\n"
    with pytest.raises(AssertionError, match="first edit missed"):
        latency.presented_delays(trace.replace("present us=106", title_only + "present us=106"), None)


def test_handler_returns(monkeypatch):
    monkeypatch.syspath_prepend(str(do.ROOT / "tests/reliability"))
    import responsiveness as latency

    monkeypatch.setattr(latency, "TEXT", "AB")
    injected = {65: 1_100_000, 66: 3_500_000}
    trace = """user pc=123 ns=1050000 root=1
user pc=123 ns=1200000 root=2
user pc=123 ns=1411100 root=1
user pc=123 ns=1420000 root=1
user pc=123 ns=3999900 root=1
user pc=123 ns=4000000 root=2
"""
    # A different process overlaps A, but hits the exclusive upper bound
    # for B. A repeated arrival in the right process must use its first hit.
    assert latency.handler_returns(trace, 123, injected, [1, 3]) == [0.3111, 0.4999]
    with pytest.raises(AssertionError, match="saw 2"):
        latency.handler_returns(trace, 123, injected, [1, 4])
    with pytest.raises(AssertionError, match="saw 0"):
        latency.handler_returns(trace, 456, injected, [1, 3])


@pytest.mark.parametrize("code,blocked", [(5, 2), (32, 1), (5, 100), (1314, 1)])
def test_boot_replace(tmp_path, monkeypatch, code, blocked):
    disk = tmp_path / "disk.timg"
    disk.write_bytes(b"old")
    replace = Path.replace
    attempts = []

    def busy(staging, target):
        assert target == disk and disk.read_bytes() == b"old"
        assert staging.read_bytes() == b"new"
        attempts.append(staging)
        if len(attempts) <= blocked:
            error = PermissionError("denied")
            error.winerror = code
            raise error
        return replace(staging, target)

    monkeypatch.setattr(Path, "replace", busy)
    monkeypatch.setattr(do.time, "sleep", lambda delay: None)
    if blocked == 100 or code == 1314:
        with pytest.raises(PermissionError, match="denied"):
            do._replace(disk, b"new")
        assert len(attempts) == (6 if blocked == 100 else 1)
        assert disk.read_bytes() == b"old"
    else:
        do._replace(disk, b"new")
        assert len(attempts) == blocked + 1
        assert disk.read_bytes() == b"new"
    assert list(tmp_path.iterdir()) == [disk]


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


def test_build_preserves_functions_for_separate_assembly(monkeypatch, tmp_path):
    # A local file with the runtime's basename can still call into the unit.
    monkeypatch.setattr(do, "USER", tmp_path / "user")
    monkeypatch.setattr(do, "BUILD", tmp_path / "build")
    app = do.USER / "sample"
    app.mkdir(parents=True)
    source = app / "sample.t27"
    source.write_text("func main() {} func callback() {}", encoding="utf-8")
    assembly = app / "urt.tasm"
    assembly.write_text("        call callback\n", encoding="utf-8")

    assert do.compiler_command([source]) == "comp --prune "
    generated, = do.compile_language([source])
    assert "callback:" not in generated.read_text(encoding="utf-8")

    sources = [source, assembly]
    assert do.compiler_command(sources) == "comp "
    generated, other = do.compile_language(sources)
    assert other == assembly
    assert "callback:" in generated.read_text(encoding="utf-8")
    assert not do.closed_program([do.KERNEL / "main.t27"])
