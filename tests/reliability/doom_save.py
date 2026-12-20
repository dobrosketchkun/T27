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
    # The v7 layout and checksum are unchanged. Its first slot stores
    # 41 seconds, while v8 stores 1453 tics in all remaining slots.
    data = mkimage.read_tree(disk.read_bytes())[mkimage.ADDED][1]["doom.sav"][1]
    assert data[6:12] == mkimage._words([8])
    legacy = data[:6] + mkimage._words([7]) + data[12:]
    disk.write_bytes(mkimage.install(disk.read_bytes(), "doom.sav", legacy, False))
    boot("restore")


if __name__ == "__main__":
    main()
