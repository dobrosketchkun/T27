"""Measure actual editor key processing against host device injection times."""
from pathlib import Path
import json
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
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
    asm, memory = tas.assemble_sources([("latency.tasm", assembly)] +
        [(p.as_posix(), p.read_text()) for p in paths if p.suffix == ".tasm"], origin=tas.generated.isa.PROGRAM_BASE)
    import mkimage
    image = mkimage.build(do.build_texe("sw/kernel")[1], [("sh", do.build_texe("sw/user/sh")[1])],
        [(name, data) for name, data in do.system_files() if name in ("screen", "ui.font")])
    image = mkimage.install(image, "latency", tas.to_texe(memory, asm.entry()), True)
    worker_paths = [Path(__file__).with_name("latwork.t27"), ROOT / "sw/ulib/urt.t27"]
    worker = do.tcomp_module().compile_sources([(p.as_posix(), p.read_text()) for p in worker_paths])
    worker_asm, worker_memory = tas.assemble_sources([("latwork.tasm", worker),
        ("urt.tasm", (ROOT / "sw/ulib/urt.tasm").read_text())], origin=tas.generated.isa.PROGRAM_BASE)
    image = mkimage.install(image, "latwork", tas.to_texe(worker_memory, worker_asm.entry()), True)
    disk = do.BUILD / "latency.timg"
    after = do.BUILD / "latency-after.timg"
    disk.write_bytes(image)
    keys = "latency\n" + "\0" * 180 + "\0\0".join("ABCDEFGHIJKLMNOPQRSTUVWXYZ") + "\0" * 80
    result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()), "--disk", str(disk),
        "--disk-out", str(after), "--frames", "400", "--mouse", "", "--input-trace"],
        input=keys.encode(), capture_output=True, timeout=120)
    trace = result.stderr.decode(errors="replace")
    (do.BUILD / "latency-input.log").write_text(trace, encoding="utf-8")
    assert result.returncode == 0, trace
    tree = mkimage.read_tree(after.read_bytes())
    assert do._guest_text(tree, "latency-document") == "ABCDEFGHIJKLMNOPQRSTUVWXYZ", tree.keys()
    assert len(tree["fill"][1]["payload"][1]) > 243 * 6, "filler must have performed real writes"
    observed = tree["latency-times"][1]
    injected = {int(k): int(ns) for k, ns in re.findall(r"input key=(\d+) frame=\d+ ns=(\d+)", trace)}
    delays = [(mkimage._word_at(observed, i) * 1_000_000 - injected[65 + i]) / 1_000_000 for i in range(26)]
    # Guest timestamps have millisecond granularity; a negative sub-ms result
    # is rounding, not a clock mismatch. Measure completion of actual redraw.
    assert min(delays) > -1 and max(delays) <= 250, delays
    (do.BUILD / "latency-result.json").write_text(json.dumps({
        "clock": "emulated milliseconds", "samples": delays, "worst_ms": max(delays),
        "limit_ms": 250, "load": "resumable fsck and restricted disk filler",
    }, indent=2), encoding="utf-8")
    print(f"ok: 26 real editor keys under filesystem load; worst redraw completion {max(delays):.3f} emulated ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
