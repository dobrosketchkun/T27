"""Build, inspect and repair a multi-file application using only guest tools."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    image = do._guest_disk(["sh", "project", "comp", "asm", "cp", "ed", "debug", "fsck"], [])
    import mkimage
    for name in ("urt.t27", "urt.tasm"):
        image = mkimage.install(image, name, mkimage._words(list(map(ord,
            (ROOT / "sw/ulib" / name).read_text(encoding="utf-8")))), False)
    script = """cp /apps/urt.t27 /system/urt.t27
cp /apps/urt.tasm /system/urt.tasm
project new /work
cd /work
ed helper.t27
d 1
a
func greeting() -> word {
 let answer = 41
 let wrong = answer + 1
 putnum(wrong)
 return " inspected"
}
.
w
q
project build
debug ./app
m app.map
a .next.tasm
f helper.t27 4
c
v answer
v wrong
n
c
ed helper.t27
d 3
i 3
 let wrong = answer + 2
.
w
q
project run
fsck
exit
"""
    output, tree = do._guest_run(image, script, "development")
    (do.BUILD / "development.log").write_text(output, encoding="utf-8")
    assert "answer = 41" in output and "wrong = 42" in output, output
    assert "helper.t27:4 in greeting" in output and "breakpoint" in output, output
    assert "43 inspected" in output and "the disk is sound" in output, output
    assert "answer + 2" in do._guest_text(tree["work"][1], "helper.t27")
    output, _ = do._guest_run((do.BUILD / "development-after.timg").read_bytes(),
        "cd /work\n./app\nfsck\nexit\n", "development-reboot")
    assert "43 inspected" in output and "the disk is sound" in output, output
    print("ok: guest multi-file build, source breakpoint, initialized locals, source step, editor repair and reboot")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
