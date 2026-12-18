"""Sample View on the same desktop and input used by the wheel screen test.

Run with the project interpreter from the repository root. The GUI profile
feature samples PCs by page table. Estimates exclude time in callees, and
the kernel and other programs are counted separately. No guest probes.
"""

from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import do


def owners(asm):
    labels = {pc: name for name, pc in asm.labels.items()}
    starts = {pc: name for name, pc in asm.labels.items() if name + ".return" in asm.labels}
    functions = {}
    name = "_start"
    for item in asm.items:
        if ".tasm:" in item.where:
            name = labels.get(item.address, name)
        else:
            name = starts.get(item.address, name)
        if item.mnemonic:
            functions[item.address] = name
    return functions


def summarize(asm, kernel_asm, trace):
    header = re.search(r"^profile fetches=(\d+) dropped=(\d+)", trace, re.M)
    if not header or int(header[2]):
        raise ValueError("missing or incomplete GUI profile")
    functions = owners(asm)
    system = owners(kernel_asm)
    roots = defaultdict(Counter)
    kernel = Counter()
    for count, pc, root in re.findall(r"^sample count=(\d+) pc=(-?\d+) (?:kernel|user root=(-?\d+))$", trace, re.M):
        if root:
            roots[root][functions.get(int(pc), "unknown")] += int(count)
        else:
            kernel[system.get(int(pc), "unmapped")] += int(count)
    # The test opens one viewer and keeps it alive. Identify its page
    # table by repeated samples in both the inflater and the scaled draw.
    candidates = [r for r, counts in roots.items()
                  if counts["inflate_match"] > 100 and counts["viewer_sample_row"] > 100]
    if len(candidates) != 1:
        raise ValueError(f"ambiguous View page table {candidates}")
    view = roots[candidates[0]]
    total = kernel.total() + sum(c.total() for c in roots.values())
    return dict(samples=total, kernel=dict(kernel.most_common()),
                other=total - kernel.total() - view.total(),
                view_root=candidates[0], functions=dict(view.most_common()))


def without_wheel(case):
    """Keep the click, pointer position and frame count while suppressing scroll."""
    events = case["mouse"].split(";")
    stationary = ";".join(",".join(event.split(",")[:3]) for event in events)
    if stationary == case["mouse"]:
        raise ValueError("wheel workload has no scroll events")
    # At 1:1 the red/black boundary is 180 pixels lower before scrolling.
    pixels = [[x, y + 180, *rgb] for x, y, *rgb in case["pixel"]]
    return dict(case, name="a picture before scrolling", mouse=stationary, pixel=pixels)


def prepare_profile(prefix):
    do.require_conda_env()
    do.BUILD = ROOT / "build" / (prefix + "_" + uuid.uuid4().hex[:12])
    os.environ["T27_BUILD_TAG"] = do.BUILD.name  # parallel build workers
    print(do.BUILD, flush=True)
    do.prepare_boot(True, {})
    # Leave the regular release GUI untouched during concurrent runs.
    target = ROOT / "build" / "rust-view-profile"
    do.FAST_GUI = target / "release" / do.GUI_EXE
    if do.cargo("build", "--release", "-p", "t27-gui", "--features", "profile",
                "--target-dir", str(target)):
        sys.exit("cannot build profiling GUI")


def main():
    prepare_profile("view")
    _, _, asm = do.build_texe("sw/app/view")
    case, = (c for c in do.load_toml(ROOT / "tests/screen/cases.toml")["case"]
             if c["name"] == "a picture under the wheel")
    metrics = {}
    control = without_wheel(case)
    if do.screen_cases(do.BUILD / "rom.bin", do.BUILD / "disk.timg", [case, control], metrics):
        sys.exit("wheel screen check failed")
    profile = do.BUILD / "screen-a-picture-under-the-wheel.profile"
    _, _, kernel = do.build_texe("sw/kernel")
    report = summarize(asm, kernel, profile.read_text(encoding="utf-8"))
    report["instructions"] = metrics[case["name"]]["instructions"]
    report["stationary"] = metrics[control["name"]]["instructions"]
    report["scroll_delta"] = report["instructions"] - report["stationary"]
    (do.BUILD / "view.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(report["instructions"], "instructions,", report["samples"], "samples")
    print(report["stationary"], "without wheel events,", report["scroll_delta"], "additional instructions")
    for group in ("functions", "kernel"):
        print(group)
        for name, count in list(report[group].items())[:10]:
            print(f"{name:26} {count:7} {100 * count / report['samples']:5.1f}%")


if __name__ == "__main__":
    main()
