"""One host-wall-hour of guest workloads, with reboot checks after every batch."""
from pathlib import Path
import json
import hashlib
import os
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    do.BUILD.mkdir(exist_ok=True)
    started = time.monotonic()
    rounds = []
    def source_digest():
        digest = hashlib.sha256()
        paths = sorted([p for p in (ROOT / "sw").rglob("*") if p.is_file()]
            + list((ROOT / "hw").rglob("*.rs")) + list((ROOT / "spec").glob("*.toml")))
        for path in paths:
            digest.update(path.relative_to(ROOT).as_posix().encode())
            digest.update(path.read_bytes())
        return digest.hexdigest()
    tested_sources = source_digest()
    (do.BUILD / "soak-result.json").write_text(json.dumps({"complete": False,
        "host_wall_seconds": 0, "source_sha256": tested_sources}), encoding="utf-8")
    while time.monotonic() - started < 3600:
        assert source_digest() == tested_sources, "guest/hardware contracts changed during soak; restart against fixed sources"
        batch = len(rounds) + 1
        entry = {"batch": batch, "started_wall_seconds": time.monotonic() - started}
        for name in ("mixed", "development", "responsiveness"):
            path = do.BUILD / f"soak-{batch}-{name}.log"
            with path.open("wb") as log:
                # Generated assembly and images have stable names. Keep this
                # long-running job separate from concurrent ordinary tests.
                script = ("import do,runpy,sys; do.BUILD=do.BUILD/'soak-work'; "
                    "do.BUILD.mkdir(exist_ok=True); "
                    f"sys.path.insert(0,{str(Path(__file__).parent)!r}); "
                    f"runpy.run_path({str(Path(__file__).with_name(name + '.py'))!r},run_name='__main__')")
                result = subprocess.run([sys.executable, "-u", "-c", script],
                    cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                    env={**os.environ, "T27_MIXED_CYCLES": "27"}, timeout=900)
            output = path.read_text(errors="replace")
            if result.returncode:
                raise AssertionError(f"soak batch {batch} {name} failed: {path}\n{output[-3000:]}")
            if name == "mixed":
                match = re.search(r"worst cycle milliseconds (\d+)", output)
                assert match, output
                entry["worst_emulated_cycle_ms"] = int(match[1])
            if name == "responsiveness":
                measurement = json.loads((do.BUILD / "soak-work/latency-result.json").read_text())
                entry["worst_editor_emulated_ms"] = measurement["worst_ms"]
        assert source_digest() == tested_sources, "guest/hardware contracts changed during soak"
        entry["finished_wall_seconds"] = time.monotonic() - started
        rounds.append(entry)
        report = {"complete": entry["finished_wall_seconds"] >= 3600,
            "host_wall_seconds": entry["finished_wall_seconds"], "mixed_cycles": batch * 27,
            "development_sessions": batch, "source_sha256": tested_sources, "rounds": rounds}
        (do.BUILD / "soak-result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"ok: soak batch {batch}; {report['host_wall_seconds']:.1f} wall seconds; "
              f"worst mixed cycle {entry['worst_emulated_cycle_ms']} emulated ms", flush=True)
    print("ok: one wall hour completed; each mixed batch restored its memory baseline and each session survived reboot")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
