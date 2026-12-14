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
        ["sh", "project", "comp", "asm", "cp", "cat", "echo", "mkdir", "crash", "fsck", "locate", "resources", "pkg", "ed"],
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
    crash = re.search(r"^kernel: app died: bad address 1000000 at (\d+)$", output, re.M)
    assert crash, output
    disk = (do.BUILD / "workstation-after.timg").read_bytes()
    script = f"locate /fault/app.map {crash[1]}\n" + """cd /work
cp good.t27 main.t27
cp main.t27 main.t27
project export /first.pkg
pkg install /first.pkg
pkg run example
ed helper.t27
d 1
a
func greeting() -> word { return "Version two" }
.
w
q
ed Package
d 1
i 1
example 2
.
w
q
project export /second.pkg
pkg install /second.pkg
pkg run example
pkg rollback example
pkg run example
pkg remove example
pkg run example
pkg rollback example
pkg run example
pkg unpack /first.pkg /restored
cd /restored
project run
fsck
exit
"""
    output, tree = do._guest_run(disk, script, "workstation-reboot")
    (do.BUILD / "workstation-reboot.out").write_text(output, encoding="utf-8")
    assert "Hello from T27" in output and "project: built app" in output, output
    assert "main.t27:3 in main" in output and "the disk is sound" in output, output
    assert "pkg: activated example 2" in output and "pkg: rolled back to 1" in output, output
    assert "Version two" in output and "pkg: removed" in output, output
    assert tree["packages"][1]["example"][1]["current"][1] == mkimage._words([49]), tree["packages"]
    assert "Version two" in do._guest_text(tree["work"][1], "helper.t27")
    assert "Hello from T27" in do._guest_text(tree["restored"][1], "helper.t27")
    # Corruption must never activate a partially extracted or unsafe package.
    disk = (do.BUILD / "workstation-reboot-after.timg").read_bytes()
    payload = tree["work"][1]["app"][1]
    payload_words = [mkimage._word_at(payload, i) for i in range(len(payload)//6)]
    def archive(entries, deps=(), name="example", version="3"):
        isa = do.tas_module().generated.isa
        words = [3, len(entries), len(name), len(version), isa.API_MAJOR, isa.API_MINOR,
                 *map(ord, name), *map(ord, version), len(deps)]
        for name, version in deps:
            words += [len(name), len(version), *map(ord, name), *map(ord, version)]
        for name, data in entries:
            words += [len(name), len(data), 13, *map(ord, name), *data]
        return mkimage._words(words)
    malformed = [
        mkimage._words([2]) + archive([("app", payload_words)])[6:],
        archive([("app", payload_words)])[:-6],
        archive([("../escape", payload_words)]),
        archive([("app", payload_words), ("app", payload_words)]),
        archive([("app", payload_words)], [("absent", "1")]),
        archive([("app", [0] * 243)]),
        archive([("app", payload_words)]) + mkimage._words([1]),
        archive([("app", payload_words)])[:24] + mkimage._words([999, 999]) + archive([("app", payload_words)])[36:],
    ]
    commands = []
    for index, data in enumerate(malformed):
        disk = mkimage.install(disk, f"bad{index}.pkg", data, False)
        commands += [f"pkg install /apps/bad{index}.pkg", "pkg info example"]
    # The kernel must independently reject stale and out-of-bounds executables.
    isa = do.tas_module().generated.isa
    for index, (field, value) in enumerate([
        (isa.TEXE_OFF_VERSION_MINOR // 3, -1),
        (isa.TEXE_OFF_LOAD // 3, 0),
        (isa.TEXE_OFF_LENGTH // 3, 999999999),
        (isa.TEXE_OFF_ENTRY // 3, 0),
    ]):
        changed = payload_words.copy()
        changed[field] = value
        disk = mkimage.install(disk, f"invalid{index}", mkimage._words(changed), True)
        commands.append(f"invalid{index}")
    commands += ["pkg run example", "fsck", "exit"]
    output, tree = do._guest_run(disk, "\n".join(commands) + "\n", "workstation-malformed")
    (do.BUILD / "workstation-malformed.out").write_text(output, encoding="utf-8")
    assert "pkg: activated" not in output and "kernel:" not in output, output
    assert output.count("example 1\n") == len(malformed), output
    assert "Hello from T27" in output and "the disk is sound" in output, output
    assert "3" not in tree["packages"][1]["example"][1], tree["packages"]
    disk = (do.BUILD / "workstation-malformed-after.timg").read_bytes()
    disk = mkimage.install(disk, "support.pkg", archive([("app", payload_words)], name="support", version="1"), False)
    disk = mkimage.install(disk, "dependent.pkg", archive([("app", payload_words)], [("support", "1")]), False)
    output, tree = do._guest_run(disk, "pkg install /apps/support.pkg\npkg install /apps/dependent.pkg\npkg run example\npkg remove support\npkg run example\npkg rollback example\npkg run example\nfsck\nexit\n", "workstation-dependencies")
    (do.BUILD / "workstation-dependencies.out").write_text(output, encoding="utf-8")
    assert "pkg: activated example 3" in output, output
    assert "dependency conflict: example requires support 1" in output, output
    assert "Hello from T27" in output and "the disk is sound" in output, output
    assert do._guest_text(tree["packages"][1]["support"][1], "current") == "1"
    disk = (do.BUILD / "workstation-dependencies-after.timg").read_bytes()
    # Version 2 is obsolete; active 1 and rollback 3 are protected.
    output, tree = do._guest_run(disk, "pkg check example\npkg prune example 1\npkg prune example 3\npkg prune example 2\npkg remove support\nfsck\nexit\n", "workstation-prune")
    assert output.count("cannot prune active or rollback version") == 2, output
    assert "pkg: pruned example 2" in output and "dependencies are valid" in output, output
    assert "the disk is sound" in output, output
    assert "2" not in tree["packages"][1]["example"][1]
    disk = (do.BUILD / "workstation-prune-after.timg").read_bytes()
    output, _ = do._guest_run(disk, "cd /work\nproject build\nexit\n", "workstation-build")
    assert "project: built app" in output, output
    report = (do.BUILD / "workstation-build.stats").read_text(encoding="utf-8")
    instructions = int(re.search(r"(\d+) instructions", report)[1])
    assert instructions < 500_000_000, instructions
    print(f"cold boot plus two-source guest build: {instructions:,} instructions")
    print("ok: guest edit/build/diagnose/crash/reboot/export/install/upgrade/rollback/remove")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
