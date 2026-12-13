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


def main():
    do.require_conda_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=5, help="number of warm preparations")
    parser.add_argument("--screen", action="store_true", help="run the scripted native desktop")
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
    report = {"platform": platform.platform(), "python": platform.python_version(),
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
    print(f"Warm median {statistics.median(times):.3f}s, range {min(times):.3f}–{max(times):.3f}s")
    if options.screen:
        start = time.perf_counter()
        do.cargo_build_fast()
        report["cargo_s"] = time.perf_counter() - start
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
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
