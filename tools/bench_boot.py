"""Measure boot preparation in an isolated build tag. Add --screen for native frames."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import do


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
    if responsiveness.run(runs=max(8, runs), varying=True):
        raise RuntimeError("editor input workload failed")
    report["input"] = json.loads((do.BUILD / "latency-result.json").read_bytes())


def main():
    do.require_conda_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=5, help="number of warm preparations")
    parser.add_argument("--screen", action="store_true", help="run the scripted native desktop")
    parser.add_argument("--workloads", action="store_true", help="check CPU, screen and loaded editor input")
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
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True)
    report = {"platform": platform.platform(), "python": platform.python_version(),
              "revision": revision.stdout.strip() or None, "processor": platform.processor(),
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
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
