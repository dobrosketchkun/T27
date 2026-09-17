"""Retain fault state after reaping and explicitly save it across reboot."""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    image = do._guest_disk(["sh", "crash", "crashes", "debug", "echo"], [])
    output, tree = do._guest_run(image, "crash\ncrashes save /report\nexit\n", "crash-report")
    assert "crash 1 pid" in output and " pc " in output, output
    assert len(tree["report"][1]) == 64 * 6
    assert len(tree["logs"][1]["crash-1"][1]) == 64 * 6
    saved = (do.BUILD / "crash-report-after.timg").read_bytes()
    output, _ = do._guest_run(saved, "crashes\ncrashes read /report\ncrashes read /logs/crash-1\nexit\n", "crash-report-reboot")
    assert "no retained crash" in output and output.count("crash 1 pid") == 2, output
    output, _ = do._guest_run(saved, "debug echo traced-hello\ns\nr\nc\nexit\n", "debug-command")
    assert "traced-hello" in output and "debug: exit 0" in output and "r2 = " in output, output
    print("ok: retained crash registers and report reboot")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
