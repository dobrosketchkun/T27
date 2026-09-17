"""Malformed directory graphs must terminate checking and refuse unsafe repair."""
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    image = do._guest_disk(["sh", "fsck", "echo"], [("bad", "retained\n")])
    import mkimage
    isa = do.tas_module().generated.isa
    reader = mkimage._Reader(image)
    apps_entry = next(e for n, _, e in reader.entries(reader.root) if n == "apps")
    apps = mkimage._word_at(apps_entry, isa.DIR_OFF_START // 3)
    bad_entry = next(e for n, _, e in reader.entries(apps) if n == "bad")
    original = mkimage._word_at(bad_entry, isa.DIR_OFF_START // 3)
    damaged = bytearray(image)
    # Locate the exact entry in the apps chain and turn it into a cycle.
    sector = apps
    stride = isa.DIR_ENTRY_WORDS * 6
    while True:
        blob = reader.sector(sector)
        offset = next((i for i in range(0, len(blob), stride) if blob[i:i+stride] == bad_entry), None)
        if offset is not None:
            at = sector * mkimage._sector_bytes() + offset
            damaged[at + isa.DIR_OFF_KIND * 2:at + isa.DIR_OFF_KIND * 2 + 6] = mkimage._word_bytes(isa.KIND_DIRECTORY)
            damaged[at + isa.DIR_OFF_START * 2:at + isa.DIR_OFF_START * 2 + 6] = mkimage._word_bytes(apps)
            break
        sector = reader.next_of(sector)
        assert sector > 0
    path = do.BUILD / "recovery-cycle.timg"
    after = do.BUILD / "recovery-cycle-after.timg"
    path.write_bytes(damaged)
    result = subprocess.run([str(do.FAST_CLI), "--rom", str(do.build_rom()), "--disk", str(path),
        "--disk-out", str(after), "--max-steps", "100000000"],
        input=b"fsck repair\necho responsive\nexit\n", capture_output=True, timeout=60)
    output = result.stdout.decode(errors="replace")
    assert result.returncode == 0 and "repair refused" in output and "responsive" in output, output
    assert mkimage._Reader(after.read_bytes()).next_of(original) == reader.next_of(original)
    print("ok: cyclic directories terminate checking; unsafe reclamation refused")
    lost = bytearray(image)
    lost[at + isa.DIR_OFF_KIND * 2:at + isa.DIR_OFF_KIND * 2 + 6] = mkimage._word_bytes(isa.KIND_FREE)
    path.write_bytes(lost)
    result = subprocess.run([str(do.FAST_CLI), "--rom", str(do.build_rom()), "--disk", str(path),
        "--disk-out", str(after), "--max-steps", "100000000"],
        input=b"fsck repair\nfsck\nexit\n", capture_output=True, timeout=60)
    output = result.stdout.decode(errors="replace")
    assert result.returncode == 0 and "repaired" in output and "the disk is sound" in output, output
    assert mkimage._Reader(after.read_bytes()).next_of(original) == isa.TABLE_FREE
    print("ok: guest fsck reclaims an orphan and persists a sound filesystem")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
