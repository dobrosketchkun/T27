"""Exercise the disk checkpoint across separate guest boots and a rebuild."""
from pathlib import Path
import subprocess

from doom_viewer import ROOT, do, doom, mkimage
from doom_motion import compile_fixture


def main():
    do.require_conda_env()
    if not do.build_tag:
        do.BUILD = ROOT / "build" / "doom-save"
    do.cargo_build_fast()
    wad = (ROOT / "_local/DOOM.WAD").read_bytes()
    rom, disk = doom.build(wad)
    clean = disk.read_bytes()
    doom.build(wad, incremental=True)
    assert disk.read_bytes() == clean
    (do.BUILD / "doom.texe").write_bytes(b"incomplete")
    doom.build(wad, incremental=True)
    assert disk.read_bytes() == clean
    program = compile_fixture(Path(__file__).with_suffix(".t27"))
    base = mkimage.install(disk.read_bytes(), "slot", program, True)
    previous = do.BUILD / "played.timg"

    def boot(mode, *flags):
        run = subprocess.run([str(do.FAST_CLI), "--rom", str(rom), "--disk", str(disk),
                              "--max-steps", "100000000", *flags],
                             input=f" slot {mode}\n exit\n".encode(),
                             capture_output=True, timeout=120, check=True)
        assert b"slot passed" in run.stdout and b"died:" not in run.stdout, run.stdout
        print("ok", mode, flush=True)

    disk.write_bytes(base)
    boot("save", "--disk-out", str(previous))
    doom.build(wad, incremental=True, previous=previous)
    disk.write_bytes(mkimage.install(disk.read_bytes(), "slot", program, True))
    boot("load")
    data = mkimage.read_tree(disk.read_bytes())[mkimage.ADDED][1]["doom.sav"][1]
    for broken in (data[:-6], data[:36] + mkimage._words([123456]) + data[42:]):
        disk.write_bytes(mkimage.install(base, "doom.sav", broken, False))
        boot("bad")
    for version, load in (("medium", "legacy"), ("v2", "load2"), ("v3", "load3")):
        disk.write_bytes(base)
        boot(version, "--disk-out", str(previous))
        disk.write_bytes(base)
        doom.carry_save(disk, previous)
        boot(load)

    disk.write_bytes(base)
    boot("slots", "--disk-out", str(previous))
    doom.build(wad, incremental=True, previous=previous)
    disk.write_bytes(mkimage.install(disk.read_bytes(), "slot", program, True))
    # Strip the actor trailer to reconstruct older files and recompute
    # the balanced checksum. Slot one holds seconds, slot two holds tics.
    entries = mkimage.read_tree(disk.read_bytes())[mkimage.ADDED][1]

    def rewrite(name, version, change):
        data = entries[name][1]
        words = [mkimage._word_at(data, i) for i in range(len(data) // 6)]
        assert words[1] == 14 and words[-1] == 2
        words[1] = version
        change(words)
        words[4] = len(words) - 30
        value = words[3] + 1
        for word in words[30:]:
            value = (value * 31 + word) % 2147483647
            if value > 1073741823:
                value -= 2147483647
        words[5] = value
        disk.write_bytes(mkimage.install(disk.read_bytes(), name, mkimage._words(words), False))

    def bad_target(words):
        words[-34] = 8193

    def old_layout(words):
        del words[-46:]

    def without_height(words):
        del words[-2]
        del words[-19]

    def without_momentum(words):
        without_height(words)
        del words[-3:-1]
        del words[-18:-16]

    def previous_layout(words):
        without_momentum(words)
        del words[-33:-31]

    rewrite("doom.sav", 14, bad_target)
    boot("bad")
    rewrite("doom.sav", 7, old_layout)
    rewrite("doom2.sav", 8, old_layout)
    rewrite("doom3.sav", 9, previous_layout)
    rewrite("doom4.sav", 11, without_momentum)
    rewrite("doom5.sav", 12, without_height)
    boot("restore")


if __name__ == "__main__":
    main()
