"""Measure boot preparation in an isolated build tag. Add --screen for native frames."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import statistics
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import do


def panel_times(lines):
    """Match the verified final panel against successful native presents."""
    frames = []
    for elapsed, line in lines:
        match = re.fullmatch(rb"present us=(\d+) cells=([0-9a-f]{16})(?: ns=\d+)?", line.strip())
        if match:
            frames.append((elapsed, int(match[1]), match[2]))
    if not frames:
        raise RuntimeError("missing desktop presentation trace")
    return next((wall, us) for wall, us, pixels in frames if pixels == frames[-1][2])


def warm_desktop():
    """Time the actual boot command, including Python startup and Cargo.

    Receipt of the trace line is an upper bound on presentation. Match only
    the stable controls, excluding the live clock and the mouse pointer.
    """
    from ui_reader import locate

    shot = do.BUILD / "warm-desktop.ppm"
    args = [sys.executable, str(ROOT / "do.py"), "boot", "--screen", "--",
            "--stats", "--frames", "120", "--mouse", "", "--trace-cells", "0,0,360,48,1",
            "--screenshot", str(shot)]
    env = dict(os.environ, T27_TIMINGS="1")
    shot.unlink(missing_ok=True)
    lines = []

    def record(stream):
        for line in stream:
            lines.append((time.perf_counter() - start, line))

    with ThreadPoolExecutor(max_workers=1) as reader:
        start = time.perf_counter()
        with subprocess.Popen(args, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as process:
            trace = reader.submit(record, process.stderr)
            try:
                status = process.wait(timeout=120)
            except subprocess.TimeoutExpired:
                process.kill()
                raise
            trace.result()
    if status:
        raise RuntimeError(b"".join(line for _, line in lines).decode(errors="replace"))
    stats = next((json.loads(line) for _, line in lines if line.startswith(b"{")), None)
    if not stats or stats["compiled"] or stats["install"] != "unchanged":
        raise RuntimeError(f"expected a warm desktop launch, got {stats}")
    for label in ("Applications", "Terminal", "Files"):
        if locate(shot, label, [0, 0, 360, 48]) is None:
            raise RuntimeError(f"missing desktop control {label}")
    wall, guest = panel_times(lines)
    return {"command_to_panel_s": wall, "emulator_to_panel_us": guest, "boot": stats}


def rebuild_trials(report, runs, output):
    """Invalidate only private cache records, without modifying source files."""
    manifest = do.BUILD / "boot.json"
    disk = do.BUILD / "disk.timg"
    initial = report["trials"][0]
    runtime = do.ULIB / "urt.t27"
    consumers = {directory.name for directory in do.program_dirs()
                 if runtime in do.program_sources(str(directory))[1]}
    targets = set(initial["compiled"])
    if "write" not in consumers or not consumers <= targets:
        raise RuntimeError("unexpected runtime dependency set")
    report["rebuilds"] = {}
    for label, invalid in [("write", {"write"}), ("user_runtime", consumers), ("all", targets)]:
        group = report["rebuilds"][label] = {"trials": []}
        for _ in range(runs):
            records = json.loads(manifest.read_bytes())
            for name in invalid:
                del records[name]
            manifest.write_text(json.dumps(records), encoding="utf-8")
            trial = {}
            start = time.perf_counter()
            do.prepare_boot(label == "all", trial)
            trial["prepare_s"] = time.perf_counter() - start
            trial["sha256"] = hashlib.sha256(disk.read_bytes()).hexdigest()
            if set(trial["compiled"]) != invalid or trial["sha256"] != initial["sha256"]:
                raise RuntimeError(f"{label} rebuilt unexpected programs or changed the image")
            group["trials"].append(trial)
            print(f"{label}: {trial['prepare_s']:.3f}s, {len(invalid)} compiled", flush=True)
            output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        times = [trial["prepare_s"] for trial in group["trials"]]
        group.update(median_s=statistics.median(times), range_s=[min(times), max(times)])


def cpu_trials(runs):
    case = next(c for c in do.load_toml(ROOT / "tests/conformance/cases.toml")["case"]
                if c["name"] == "crypto")
    args = do.emulator_args(case["program"])
    trials = []
    for _ in range(runs):
        start = time.perf_counter()
        result = subprocess.run([str(do.FAST_CLI), *args, "--stats", "--max-steps", str(case["steps"])],
                                input=case.get("stdin", "").encode(), capture_output=True, timeout=180)
        elapsed = time.perf_counter() - start
        if result.returncode != case["exit"] or not do.output_matches(result.stdout.decode(), case["stdout"]):
            raise RuntimeError(f"CPU workload failed: {result.stdout!r} {result.stderr!r}")
        steps = int(re.search(rb"(\d+) instructions,", result.stderr)[1])
        if trials and steps != trials[0]["instructions"]:
            raise RuntimeError("CPU workload instruction count changed")
        trials.append({"elapsed_s": elapsed, "instructions": steps, "instructions_per_s": steps / elapsed})
    return trials


def workloads(report, rom, disk, runs):
    report["cpu"] = cpu_trials(runs)
    print(f"CPU median {statistics.median(t['instructions_per_s'] for t in report['cpu']):,.0f} instructions/s")
    names = {"graphical desktop", "moving", "edited in a window", "file manager",
             "a window at rest", "a picture under the wheel"}
    cases = [case for case in do.load_toml(ROOT / "tests/screen/cases.toml")["case"]
             if case["name"] in names]
    if {c["name"] for c in cases} != names:
        raise RuntimeError("missing benchmark screen case")
    report["graphics"] = {}
    if do.screen_cases(rom, disk, cases, report["graphics"]):
        raise RuntimeError("graphical workload assertions failed")
    sys.path.insert(0, str(ROOT / "tests/reliability"))
    import responsiveness
    # One scripted run types 26 keys. Keep at least 200 observations.
    if responsiveness.run(runs=max(8, runs), varying=True, stagger=True, require_replay=True):
        raise RuntimeError("editor input workload failed")
    report["input"] = json.loads((do.BUILD / "latency-result.json").read_bytes())


def main():
    do.require_conda_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=5, help="number of warm preparations")
    parser.add_argument("--screen", action="store_true", help="run the scripted native desktop")
    parser.add_argument("--workloads", action="store_true", help="check CPU, screen and loaded editor input")
    parser.add_argument("--rebuilds", action="store_true", help="time Write, user runtime and full cache misses")
    options = parser.parse_args()
    if options.runs < 1:
        parser.error("--runs must be positive")

    # Workers re-import do on Windows. They need the same tag as the parent.
    tag = "perf_" + uuid.uuid4().hex[:12]
    os.environ["T27_BUILD_TAG"] = tag
    do.BUILD = ROOT / "build" / tag
    do.BUILD.mkdir(parents=True)
    print(f"Results in {do.BUILD}", flush=True)
    trials = []
    revision = (subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                               capture_output=True).stdout.strip() if shutil.which("git") else None)
    report = {"platform": platform.platform(), "python": platform.python_version(),
              "revision": revision, "processor": platform.processor(),
              "jobs": os.getenv("T27_JOBS", "default"), "trials": trials}
    output = do.BUILD / "boot-results.json"
    for index in range(options.runs + 1):
        trial = {}
        start = time.perf_counter()
        args = do.prepare_boot(index == 0, trial)
        trial["prepare_s"] = time.perf_counter() - start
        disk = do.BUILD / "disk.timg"
        trial["sha256"] = hashlib.sha256(disk.read_bytes()).hexdigest()
        if index and (trial["compiled"] or trial["install"] != "unchanged"
                      or trial["sha256"] != trials[0]["sha256"]):
            raise RuntimeError("warm boot changed the system or rebuilt a target")
        trials.append(trial)
        print(f'{trial["install"]}: {trial["prepare_s"]:.3f}s, '
              f'{len(trial["compiled"])} compiled', flush=True)
        output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    times = [t["prepare_s"] for t in trials[1:]]
    report["warm_median_s"] = statistics.median(times)
    report["warm_range_s"] = [min(times), max(times)]
    print(f"Warm median {statistics.median(times):.3f}s, range {min(times):.3f}–{max(times):.3f}s")
    if options.rebuilds:
        rebuild_trials(report, options.runs, output)
    if options.screen or options.workloads:
        start = time.perf_counter()
        do.cargo_build_fast()
        report["cargo_s"] = time.perf_counter() - start
    if options.screen:
        start = time.perf_counter()
        result = subprocess.run(
            [str(do.FAST_GUI), "--rom", args[args.index("--rom") + 1], "--disk", str(disk),
             "--stats", "--frames", "120", "--mouse", "", "--screenshot", str(do.BUILD / "desktop.ppm")],
            input=b"", capture_output=True, timeout=120, check=True)
        report["desktop_run_s"] = time.perf_counter() - start
        trace = result.stderr.decode(errors="replace")
        print(trace, end="")
        report["first_guest_frame_us"] = int(re.search(r"first guest frame in (\d+) us", trace)[1])
        report["guest_instructions"] = int(re.search(r"(\d+) instructions over", trace)[1])
    if options.workloads:
        workloads(report, Path(args[args.index("--rom") + 1]), disk, options.runs)
    if options.screen:
        # The real command persists its disk. Run after the repeatable fixtures.
        launches = report["warm_desktop"] = []
        for _ in range(options.runs):
            launches.append(warm_desktop())
            print(f'Command to desktop controls {launches[-1]["command_to_panel_s"]:.3f}s', flush=True)
            output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        report["command_to_panel_median_s"] = statistics.median(
            trial["command_to_panel_s"] for trial in launches)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
