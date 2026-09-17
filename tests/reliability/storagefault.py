"""Device transfer/flush failures must not publish damaged working state."""
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do

def run():
    do.require_conda_env()
    do.cargo_build_fast()
    image = do._guest_disk(["sh", "cat", "fsck"], [])
    tas = do.tas_module()
    import mkimage
    paths = [Path(__file__).with_suffix(".t27"), ROOT / "sw/ulib/urt.t27"]
    assembly = do.tcomp_module().compile_sources([(p.as_posix(), p.read_text(encoding="utf-8")) for p in paths])
    asm, memory = tas.assemble_sources([("storagefault.tasm", assembly), ("urt.tasm", (ROOT / "sw/ulib/urt.tasm").read_text())], origin=tas.generated.isa.PROGRAM_BASE)
    image = mkimage.install(image, "storagefault", tas.to_texe(memory, asm.entry()), True)
    # Retain explicit coverage of the legacy atomic-image mode. A slightly
    # smaller logical volume does not opt into automatic journal reservation;
    # journal.py separately exercises every incremental persistence phase.
    legacy = bytearray(image)
    at = tas.generated.isa.SUPERBLOCK_SECTOR * mkimage._sector_bytes() + tas.generated.isa.SUPER_OFF_SECTORS * 2
    legacy[at:at + 6] = mkimage._words([tas.generated.isa.SECTORS - 1])
    image = bytes(legacy)
    for operation in ("read", "write", "flush"):
        disk = do.BUILD / f"storagefault-{operation}.timg"
        disk.write_bytes(image)
        result = subprocess.run([str(do.FAST_CLI), "--rom", str(do.build_rom()), "--disk", str(disk),
            "--disk-out", str(disk), "--block-fault", f"{operation}:1", "--max-steps", "200000000"],
            input=b"storagefault\nexit\n", capture_output=True, timeout=60)
        output = result.stdout.decode(errors="replace")
        assert "I/O failure contained" in output and "FAIL" not in output, output
        assert result.returncode != 0 and b"preserving last committed" in result.stderr, result.stderr
        tree = mkimage.read_tree(disk.read_bytes())
        assert do._guest_text(tree, "durable") == "old" and "unsafe" not in tree
        output, _ = do._guest_run(disk.read_bytes(), "cat /durable\nfsck\nexit\n", f"storagefault-{operation}-reboot")
        assert "old" in output and "the disk is sound" in output, output
        print(f"ok: {operation} failure reported; mutation stopped; durable data survives reboot")
    return 0

if __name__ == "__main__":
    raise SystemExit(run())
