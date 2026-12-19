"""Measure actual editor key processing against host device injection times."""
from pathlib import Path
import argparse
import json
import random
import re
import statistics
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


TEXT = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ORIGIN = (90, 176)


def presented_delays(trace, screenshot):
    """Identify each rendered character by its entire final cell, including paper."""
    from ui_reader import locate
    assert locate(screenshot, TEXT, style=3) == ORIGIN, "unexpected final text or position"
    presses = {int(k): (int(us), int(ns)) for k, ns, us in re.findall(
        r"input key=(\d+) frame=\d+ ns=(\d+) us=(\d+)", trace)}
    frames = [(int(us), int(ns), re.findall(r".{16}", cells)) for us, cells, ns in re.findall(
        r"present us=(\d+) cells=([a-f0-9]+) ns=(\d+)", trace)]
    assert frames, "no successful native presentations"
    last_us, _, final = frames[-1]
    assert len(final) == len(set(final)) == len(TEXT), (
        f"incomplete native presentation at {last_us} us, "
        f"{len(set(final))} distinct cells, final key at {presses[ord(TEXT[-1])][0]} us")
    # The editor is idle until A. A title-only repaint here can leave the
    # first typed character waiting for the end of the frontend turn.
    first_us, first_ns = presses[ord(TEXT[0])]
    first_row = next(row for us, ns, row in frames if us >= first_us and ns >= first_ns)
    assert first_row[0] == final[0], "first edit missed the first presentation"
    flushes = [(int(a), int(b)) for a, b in re.findall(
        r"flush start_us=(\d+) end_us=(\d+)", trace)]
    assert flushes, "disk flush tracing missing"
    phases = [tuple(map(int, row)) for row in re.findall(
        r"bytes=(\d+) write_start_us=(\d+) sync_start_us=(\d+) sync_end_us=(\d+)", trace)]
    assert phases and all(write <= sync <= done for _, write, sync, done in phases)
    # This fixture starts with one mount checkpoint. Each subsequent
    # transaction flushes log, header, home sectors, then cleared header.
    assert len(flushes) == len(phases) + 1 and len(phases) % 4 == 0
    replay = [(flushes[i + 2][1], flushes[i + 3][0]) for i in range(0, len(phases), 4)]
    totals = {"bytes": sum(size for size, *_ in phases), "count": len(phases),
              "keys_during_replay": 0,
              "write_ms": sum(sync - write for _, write, sync, _ in phases) / 1000,
              "sync_ms": sum(done - sync for _, _, sync, done in phases) / 1000}
    intervals = {"flush": flushes, "write": [(w, s) for _, w, s, _ in phases],
                 "sync": [(s, d) for _, _, s, d in phases]}
    delays, visible = [], []
    blocked = {phase: [] for phase in intervals}
    for i, letter in enumerate(TEXT):
        start, injected_ns = presses[ord(letter)]
        expected = final[i]
        end, presented_ns = next((us, ns) for us, ns, row in frames if row[i] == expected)
        assert end >= start and presented_ns >= injected_ns, letter
        visible.append((presented_ns - injected_ns) / 1_000_000)
        if any(ack <= start and end <= commit for ack, commit in replay):
            totals["keys_during_replay"] += 1
        delays.append((end - start) / 1000)
        # A single flush can delay multiple queued keys. This measures the
        # overlap for each key, not total time spent flushing the disk.
        for phase, spans in intervals.items():
            overlap = sum(max(0, min(end, b) - max(start, a)) for a, b in spans)
            blocked[phase].append(overlap / 1000)
    return delays, blocked, totals, visible


def summary(samples):
    return {"median": statistics.median(samples), "p95": sorted(samples)[(95 * len(samples) - 1) // 100],
            "worst": max(samples)}


def run(runs=1, varying=False, sectors=0, stagger=False, require_replay=False):
    do.require_conda_env()
    do.cargo_build_fast()
    tas = do.tas_module()
    _, paths = do.program_sources("sw/app/write")
    sources = []
    for path in paths:
        if path.suffix != ".t27": continue
        source = path.read_text(encoding="utf-8")
        if path.name == "f_loop.t27":
            source = source.replace("func main()", "func original_main()")
            source = source.replace("func a_key_arrived()", "func production_key_arrived()")
        sources.append((path.as_posix(), source))
    fixture = Path(__file__).with_suffix(".t27")
    sources.append((fixture.as_posix(), fixture.read_text()))
    assembly = do.tcomp_module().compile_sources(sources)
    # A label adds no guest instructions. Observe the return independently
    # of the subsequent SYS_TICKS call and its millisecond rounding.
    assembly, count = re.subn(r"(?m)^([ \t]*call[ \t]+production_key_arrived[ \t]*)$",
                              r"\1\nlatency_return:", assembly)
    assert count == 1, "expected one call to the production key handler"
    asm, memory = tas.assemble_sources([("latency.tasm", assembly)] +
        [(p.as_posix(), p.read_text()) for p in paths if p.suffix == ".tasm"], origin=tas.generated.isa.PROGRAM_BASE)
    import mkimage
    from bench_view import owners
    _, kernel, kernel_asm = do.build_texe("sw/kernel")
    kernel_sites = owners(kernel_asm)
    image = mkimage.build(kernel, [("sh", do.build_texe("sw/user/sh")[1])],
        [(name, data) for name, data in do.system_files() if name in ("screen", "ui.font")])
    image = mkimage.install(image, "latency", tas.to_texe(memory, asm.entry()), True)
    worker_paths = [Path(__file__).with_name("latwork.t27"), ROOT / "sw/ulib/urt.t27"]
    worker = do.tcomp_module().compile_sources(
        [("load.t27", f"const FILL_STEP = {int(varying)}\nconst FILL_LIMIT = {sectors}\n")] +
        [(p.as_posix(), p.read_text()) for p in worker_paths])
    worker_asm, worker_memory = tas.assemble_sources([("latwork.tasm", worker),
        ("urt.tasm", (ROOT / "sw/ulib/urt.tasm").read_text())], origin=tas.generated.isa.PROGRAM_BASE)
    image = mkimage.install(image, "latwork", tas.to_texe(worker_memory, worker_asm.entry()), True)
    disk = do.BUILD / "latency.timg"
    after = do.BUILD / "latency-after.timg"
    disk.write_bytes(image)
    from ui_reader import coverage
    glyph = coverage("A", 3)
    grid = ",".join(map(str, (*ORIGIN, len(glyph[0]), len(glyph), len(TEXT))))
    host, guest, written, totals = [], [], [], []
    blocked = {"flush": [], "write": [], "sync": []}
    injections = []
    for trial in range(runs):
        timings, delays, words, overlaps, charges, sites, visible, returns = measure(
            disk, after, grid, trial, varying, asm.labels["latency_return"], stagger)
        # The PC identifies what was executing at injection, not where
        # the entire delay was spent. User addresses vary by process.
        for key, delay, present, elapsed in zip(TEXT, delays, visible, returns):
            pc, mode = sites[ord(key)]
            injections.append(dict(trial=trial, key=key, delay_ms=delay, present_ms=present,
                                   handler_return_ms=elapsed, pc=pc, mode=mode,
                                   kernel_site=kernel_sites.get(pc) if mode == "kernel" else None))
        if sectors:
            assert words == sectors * 243, f"trial {trial}: expected {sectors} sectors, wrote {words // 243}"
        host.extend(timings)
        for phase in blocked:
            blocked[phase].extend(overlaps[phase])
        totals.append(charges)
        guest.extend(delays)
        written.append(words)
    # A launches the workers and B may catch the first restricted write.
    sustained = [row for row in injections if row["key"] >= "C"]
    first = summary([row["present_ms"] for row in injections if row["key"] == TEXT[0]])
    visible_stats = summary([row["present_ms"] for row in sustained])
    return_stats = summary([row["handler_return_ms"] for row in sustained])
    rank = (95 * len(host) - 1) // 100
    host_p95 = sorted(host)[rank]
    guest_p95 = sorted(guest)[rank]
    during_replay = sum(trial["keys_during_replay"] for trial in totals)
    (do.BUILD / "latency-result.json").write_text(json.dumps({
        "clock": "emulated milliseconds", "samples": guest, "worst_ms": max(guest),
        "median_ms": statistics.median(guest), "p95_ms": guest_p95,
        "first_present_ms": first,
        "first_handler_return_ms": summary([row["handler_return_ms"] for row in injections
                                             if row["key"] == TEXT[0]]),
        "sustained_ms": {"present": visible_stats,
                         "handler_return": return_stats,
                         "completion": summary([row["delay_ms"] for row in sustained])},
        "filler_words_per_run": written,
        "injections": injections, "sector_limit": sectors, "stagger": stagger,
        "keys_overlapping_flush": sum(delay > 0 for delay in blocked["flush"]),
        "keys_during_replay": during_replay,
        "varying_payload": varying, "incremental_flushes_per_run": totals,
        "limit_ms": 250, "load": "resumable fsck and restricted disk filler",
        "host_present_ms": {"samples": host, "median": statistics.median(host),
                            **{f"{name}_overlap_ms": values for name, values in blocked.items()},
                            "p95": host_p95, "worst": max(host)},
    }, indent=2), encoding="utf-8")
    if require_replay:
        assert during_replay, "no key was injected and presented between the header and home barriers"
    print(f"ok: {len(host)} keys, {during_replay} during replay, guest tick p95 {guest_p95:.3f}, worst {max(guest):.3f} emulated ms, "
          f"first key presentation median {first['median']:.3f}, sustained presentation p95 {visible_stats['p95']:.3f}, "
          f"sustained handler return p95 {return_stats['p95']:.3f} emulated ms, "
          f"host presentation median {statistics.median(host):.3f}, p95 {host_p95:.3f}, "
          f"worst {max(host):.3f} ms ({blocked['flush'][host.index(max(host))]:.3f} ms flushing), "
          f"filler wrote at least {min(written)} words per run")
    return 0


def key_script(trial, stagger):
    # Vary the phase relative to checkpoints without adding typing time.
    gaps = [2] * (len(TEXT) - 1)
    if stagger:
        gaps[:24] = [1, 3] * 12
        random.Random(trial).shuffle(gaps)
    return "latency\n" + "\0" * 180 + TEXT[0] + "".join(
        "\0" * gap + letter for gap, letter in zip(gaps, TEXT[1:])) + "\0" * 80


def handler_returns(trace, pc, injected, ticks):
    # Different programs can reach the same virtual PC. Only one address
    # space should hit it between every key and the tick sampled afterward.
    by_root = {}
    for ns, root in re.findall(rf"^user pc={pc} ns=(\d+) root=(-?\d+)$", trace, re.MULTILINE):
        by_root.setdefault(root, []).append(int(ns))
    windows = [(injected[ord(key)], (tick + 1) * 1_000_000)
               for key, tick in zip(TEXT, ticks, strict=True)]
    candidates = []
    for hits in by_root.values():
        # An interrupt can resume at the same instruction. Count first arrival.
        times = [next((ns for ns in hits if start <= ns < end), None) for start, end in windows]
        if None not in times:
            candidates.append(times)
    assert len(candidates) == 1, f"expected one handler address space, saw {len(candidates)}"
    return [(ns - start) / 1_000_000 for ns, (start, _) in zip(candidates[0], windows)]


def measure(disk, after, grid, trial, varying, return_pc, stagger=False):
    import mkimage
    keys = key_script(trial, stagger)
    shot = do.BUILD / "latency.ppm"
    result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()), "--disk", str(disk),
        "--trace-user-pc", str(return_pc), "--trace-cells", grid, "--screenshot", str(shot),
        "--disk-out", str(after), "--frames", "400", "--mouse", "", "--input-trace"],
        input=keys.encode(), capture_output=True, timeout=120)
    trace = result.stderr.decode(errors="replace")
    log = f"latency-input-{trial}.log" if trial else "latency-input.log"
    (do.BUILD / log).write_text(trace, encoding="utf-8")
    assert result.returncode == 0, trace
    tree = mkimage.read_tree(after.read_bytes())
    assert do._guest_text(tree, "latency-document") == "ABCDEFGHIJKLMNOPQRSTUVWXYZ", tree.keys()
    payload = tree["fill"][1]["payload"][1]
    words = len(payload) // 6
    assert words > 243, "filler must have performed real writes"
    assert all(mkimage._word_at(payload, i) == (i // 243 if varying else 0)
               for i in range(0, words, 243)), "wrong filler contents"
    observed = tree["latency-times"][1]
    injected = {int(k): int(ns) for k, ns in re.findall(r"input key=(\d+) frame=\d+ ns=(\d+)", trace)}
    ticks = [mkimage._word_at(observed, i) for i in range(len(TEXT))]
    returns = handler_returns(trace, return_pc, injected, ticks)
    delays = [(tick * 1_000_000 - injected[ord(key)]) / 1_000_000 for key, tick in zip(TEXT, ticks)]
    # Guest timestamps have millisecond granularity; a negative sub-ms result
    # is rounding, not a clock mismatch.
    assert max(returns) <= 250, returns
    assert min(delays) > -1 and max(delays) <= 250, delays
    timings, overlaps, charges, visible = presented_delays(trace, shot)
    sites = {int(key): (int(pc), mode) for key, pc, mode in re.findall(
        r"input key=(\d+) frame=\d+ ns=\d+ us=\d+ pc=(-?\d+) mode=(\w+)", trace)}
    return timings, delays, words, overlaps, charges, sites, visible, returns


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--varying", action="store_true", help="give each filler sector a unique sequence number")
    parser.add_argument("--sectors", type=int, default=0, help="require an exact filler volume, zero for continuous writes")
    parser.add_argument("--stagger", action="store_true", help="vary key spacing per run at the same mean rate")
    parser.add_argument("--require-replay", action="store_true", help="require a complete key repaint during journal replay")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    if args.sectors < 0 or args.sectors == 1:
        parser.error("--sectors must be zero or at least two")
    raise SystemExit(run(args.runs, args.varying, args.sectors, args.stagger, args.require_replay))
