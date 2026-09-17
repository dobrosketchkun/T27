"""Drive real guest tools through a build failure and a second boot."""
from pathlib import Path
import sys
import re

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    image = do._guest_disk(
        ["sh", "project", "comp", "asm", "cp", "cat", "echo", "mkdir", "crash", "fsck", "locate", "resources"],
        [("broken.t27", "func main() { this is not valid }\n"),
         ("fault.t27", "func main() {\n let bad = 1000000\n puts(@bad)\n exit(0)\n}\n"),
         ("failure", "missing-program\necho WRONG > /continued\n"),
         ("pipeline", "missing-program | cat\necho WRONG > /continued\n"),
         ("badcd", "cd /does-not-exist\necho WRONG > /continued\n")])
    import mkimage
    # The SDK is normally deployed by system_files; keep this fixture small.
    for name in ["urt.t27", "urt.tasm"]:
        data = mkimage._words([ord(c) for c in (ROOT / "sw/ulib" / name).read_text(encoding="utf-8")])
        image = mkimage.install(image, name, data, False)
    script = """cp /apps/urt.t27 /system/urt.t27
cp /apps/urt.tasm /system/urt.tasm
project new /work
cd /work
project run
cp main.t27 good.t27
cp /apps/broken.t27 main.t27
project build
project errors
./app
sh -e /apps/failure
sh -e /apps/pipeline
sh -e /apps/badcd
crash
echo survived
project new /fault
cd /fault
cp /apps/fault.t27 main.t27
project run
resources
exit
"""
    output, tree = do._guest_run(image, script, "workstation")
    (do.BUILD / "workstation.out").write_text(output, encoding="utf-8")
    assert output.count("Hello from T27") == 2, output
    assert "comp: main.t27:" in output, output
    assert "survived" in output, output
    assert "continued" not in tree and "/continued" not in tree, tree.keys()
    crash = re.search(r"kernel: \./app .* at (\d+)", output)
    assert crash, output
    disk = (do.BUILD / "workstation-after.timg").read_bytes()
    output, tree = do._guest_run(disk, f"locate /fault/app.map {crash[1]}\ncd /work\ncp good.t27 main.t27\nproject run\nfsck\nexit\n", "workstation-reboot")
    (do.BUILD / "workstation-reboot.out").write_text(output, encoding="utf-8")
    assert "Hello from T27" in output and "project: built app" in output, output
    assert "main.t27:3" in output and "the disk is sound" in output, output
    print("ok: guest multi-file build, diagnostics, last-good executable, script failures, crash, reboot")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
