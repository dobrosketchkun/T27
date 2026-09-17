"""Guest prepares/publishes updates; the guest ROM selects, falls back and rescues."""
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do

def run():
    do.require_conda_env()
    initial = do._guest_disk(["sh", "bootctl", "echo", "cat", "cp", "fsck"], [])
    tas = do.tas_module()
    isa = tas.generated.isa
    import mkimage
    asm, memory = tas.assemble_sources([("hang.tasm", "_start: j _start\n")], origin=isa.PROGRAM_BASE)
    initial = mkimage.install(initial, "hang", tas.to_texe(memory, asm.entry()), True)
    output, _ = do._guest_run(initial, "echo preserved > /document\nexit\n", "update-baseline")
    baseline = (do.BUILD / "update-baseline-after.timg").read_bytes()
    output, _ = do._guest_run(baseline, "bootctl prepare next\necho updated > /systems/next/system/release\nbootctl seal next\nbootctl stage next\nexit\n", "update-stage")
    assert "candidate staged" in output, output
    staged = (do.BUILD / "update-stage-after.timg").read_bytes()
    damaged_output, damaged_tree = do._guest_run(staged,
        "bootctl rollback\necho damaged > /systems/next/kernel\nbootctl stage next\nbootctl status\nexit\n", "update-damaged")
    assert "invalid or damaged release bundle" in damaged_output and "candidate staged" not in damaged_output, damaged_output
    assert "active 0" in damaged_output and do._guest_text(damaged_tree, "document") == "preserved\n"
    output, tree = do._guest_run(staged, "cat /system/release\nbootctl status\nbootctl confirm\nbootctl health next\nbootctl confirm\nexit\n", "update-confirm")
    assert "updated" in output and "state 2" in output and "candidate confirmed" in output, output
    assert "operation failed" in output and "candidate health checks passed" in output, output
    assert "boot-health" in output and 'usage: sh' not in output, output
    assert do._guest_text(tree, "document") == "preserved\n"
    confirmed = (do.BUILD / "update-confirm-after.timg").read_bytes()
    output, _ = do._guest_run(confirmed, "cat /system/release\nbootctl status\nbootctl rollback\nexit\n", "update-rollback")
    assert "updated" in output and "state 0" in output, output
    output, tree = do._guest_run((do.BUILD / "update-rollback-after.timg").read_bytes(), "bootctl status\ncat /document\nexit\n", "update-rolled-back")
    assert "active 0" in output and do._guest_text(tree, "document") == "preserved\n", output
    print("ok: guest update switches kernel/base together, confirms and rolls back without moving user data", flush=True)

    # A candidate that never reaches the kernel still leaves a durable attempt
    # marker. The next real boot must choose the known-good original system.
    output, _ = do._guest_run(baseline, "bootctl prepare bad\ncp /apps/hang /systems/bad/kernel\nbootctl seal bad\nbootctl stage bad\nexit\n", "update-bad-stage")
    assert "candidate staged" in output, output
    attempted = do.BUILD / "update-bad-attempt.timg"
    result = subprocess.run([str(do.FAST_CLI), "--rom", str(do.build_rom()),
        "--disk", str(do.BUILD / "update-bad-stage-after.timg"), "--disk-out", str(attempted),
        "--max-steps", "2000000"], input=b"", capture_output=True, timeout=60)
    assert attempted.exists() and b"T27. `help`" not in result.stdout, result.stdout
    raw = attempted.read_bytes()
    assert mkimage._word_at(raw, isa.BOOT_STATE // 3) == 2
    output, tree = do._guest_run(raw, "bootctl status\ncat /document\nbootctl resume\nexit\n", "update-fallback")
    assert "rescue:" in output and "active 0" in output and "state 0" in output, output
    assert do._guest_text(tree, "document") == "preserved\n"
    print("ok: non-booting candidate falls back on reboot and preserves user data", flush=True)

    # Simulate a broken *confirmed* selection. Recovery cannot depend on that
    # kernel running bootctl: the independent boot switch must bypass it.
    broken = bytearray(raw)
    for offset, value in ((isa.BOOT_ACTIVE, mkimage._word_at(raw, isa.BOOT_CANDIDATE // 3)),
                          (isa.BOOT_ACTIVE_SYSTEM, mkimage._word_at(raw, isa.BOOT_CANDIDATE_SYSTEM // 3)),
                          (isa.BOOT_STATE, 0)):
        broken[offset * 2:offset * 2 + 6] = mkimage._words([value])
    forced = do.BUILD / "update-forced-rescue.timg"
    forced.write_bytes(broken)
    result = subprocess.run([str(do.FAST_CLI), "--rom", str(do.build_rom()), "--rescue",
        "--disk", str(forced), "--disk-out", str(forced), "--max-steps", "200000000"],
        input=b"bootctl status\ncat /document\nbootctl rollback\nexit\n", capture_output=True, timeout=60)
    output = result.stdout.decode(errors="replace")
    assert result.returncode == 0 and "system 0 rescue 1" in output and "preserved" in output, output
    assert mkimage._word_at(forced.read_bytes(), isa.BOOT_ACTIVE // 3) == 0
    print("ok: independent rescue switch bypasses a broken confirmed kernel", flush=True)

    output, _ = do._guest_run(confirmed, "bootctl rescue\nexit\n", "update-rescue-select")
    output, tree = do._guest_run((do.BUILD / "update-rescue-select-after.timg").read_bytes(),
        "bootctl status\ncp /document /rescued\nfsck\nbootctl resume\nexit\n", "update-rescue")
    assert "rescue:" in output and "system 0 rescue 1" in output and "the disk is sound" in output, output
    assert do._guest_text(tree, "rescued") == "preserved\n"
    print("ok: original rescue boot checks the disk and copies user data", flush=True)

    # Stop halfway through ordinary guest preparation, before publication.
    disk = do.BUILD / "update-interrupted-input.timg"
    disk.write_bytes(baseline)
    interrupted = do.BUILD / "update-interrupted.timg"
    stopped = subprocess.run([str(do.FAST_CLI), "--rom", str(do.build_rom()), "--disk", str(disk),
        "--disk-out", str(interrupted), "--max-steps", "2000000"],
        input=b"bootctl prepare partial\n", capture_output=True, timeout=60)
    raw = interrupted.read_bytes()
    assert mkimage._word_at(raw, isa.BOOT_STATE // 3) == 0
    assert b"bootctl prepare partial" in stopped.stdout, stopped.stdout
    tree = mkimage.read_tree(raw)
    versions = tree.get("systems", ("dir", {}))[1]
    partial = versions.get("partial", ("dir", {}))[1]
    # Incremental persistence may retain only the preceding checkpoint, so an
    # uncommitted preparation directory need not survive. Never publish it.
    assert "system" not in partial, "interruption must precede a complete base"
    output, tree = do._guest_run(raw, "bootctl stage partial\ncat /document\nbootctl status\nexit\n", "update-interrupted-reboot")
    assert "candidate staged" not in output and "active 0" in output, output
    assert do._guest_text(tree, "document") == "preserved\n"
    print("ok: interrupted preparation cannot publish an incomplete system", flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(run())
