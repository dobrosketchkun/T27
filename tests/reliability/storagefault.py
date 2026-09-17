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
    for operation in ("read", "write", "flush"):
        disk = do.BUILD / f"storagefault-{operation}.timg"
        disk.write_bytes(image)
        rom = do.build_rom()
        def attempt(nth):
            disk.write_bytes(image)
            return subprocess.run([str(do.FAST_CLI), "--rom", str(rom), "--disk", str(disk),
                "--disk-out", str(disk), "--block-fault", f"{operation}:{nth}", "--max-steps", "200000000"],
                input=b"storagefault\nexit\n", capture_output=True, timeout=60)
        # Mounting and committing the baseline also issue device commands.
        # Locate the first failure after the guest's durable-baseline marker,
        # without tying the test to a particular kernel/program image size.
        low, high = 1, 65536
        assert b"FAULT-READY" in attempt(high).stdout
        while low < high:
            middle = (low + high) // 2
            if b"FAULT-READY" in attempt(middle).stdout:
                high = middle
            else:
                low = middle + 1
        result = attempt(low)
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
