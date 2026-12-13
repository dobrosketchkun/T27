"""Exercise real guest redo/recovery with durable sector-prefix failures."""
from pathlib import Path
import re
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
    paths = [Path(__file__).with_suffix(".t27"), ROOT / "sw/ulib/urt.t27", ROOT / "sw/flib/files.t27"]
    source = do.tcomp_module().compile_sources([(p.as_posix(), p.read_text(encoding="utf-8")) for p in paths])
    asm, memory = tas.assemble_sources([("journal.tasm", source), ("urt.tasm", (ROOT / "sw/ulib/urt.tasm").read_text())], origin=tas.generated.isa.PROGRAM_BASE)
    image = mkimage.install(image, "journal", tas.to_texe(memory, asm.entry()), True)
    rom = do.build_rom()
    sector_bytes = tas.generated.isa.SECTOR_TRYTES * 2

    def execute(raw, script, label, fault=None):
        # Cases consume the returned bytes and keep individual logs. Reuse
        # the scratch disk rather than retaining dozens of full images.
        disk = do.BUILD / "journal-work.timg"
        disk.write_bytes(raw)
        args = [str(do.FAST_CLI), "--rom", str(rom), "--disk", str(disk), "--disk-out", str(disk),
                "--max-steps", "100000000", "--stats", "--power-cut"]
        if fault: args += ["--block-fault", fault]
        # Use the shell's history opt-out. Otherwise its own save precedes
        # the transaction under test and consumes the injected write failure.
        commands = "".join(" " + line for line in script.splitlines(keepends=True))
        result = subprocess.run(args, input=commands.encode(), capture_output=True, timeout=90)
        output = result.stdout.decode(errors="replace")
        stats = result.stderr.decode(errors="replace")
        (do.BUILD / f"journal-{label}.log").write_text(output + stats, encoding="utf-8")
        return disk.read_bytes(), output, stats

    baseline, output, _ = execute(image, "journal\nexit\n", "baseline")
    assert "SAVE-ACK" in output, output
    superblock = tas.generated.isa.SUPERBLOCK_SECTOR * sector_bytes
    log_start = mkimage._word_at(baseline[superblock:], tas.generated.isa.SUPER_OFF_JOURNAL // 3)
    assert log_start > 0
    header = log_start * sector_bytes
    for label, at, value in [
        ("obsolete-format", superblock + tas.generated.isa.SUPER_OFF_VERSION * 2, 3),
        ("missing-journal", superblock + tas.generated.isa.SUPER_OFF_JOURNAL * 2, 0),
        ("obsolete-header", header + 6, 1),
    ]:
        damaged = bytearray(baseline)
        damaged[at:at + 6] = mkimage._words([value])
        after, output, _ = execute(bytes(damaged), "exit\n", label)
        assert "invalid committed journal" in output, (label, output)
        assert after == bytes(damaged), "unsupported storage must fail before writing"
    # Measure startup, save and exit together. Interrupt every physical
    # sector write and include an uninterrupted trial just beyond the end.
    _, _, idle = execute(baseline, "exit\n", "idle-volume")
    _, output, saved = execute(baseline, "journal change\nexit\n", "save-volume")
    assert "SAVE-ACK" in output
    written = lambda text: int(re.search(r"persisted_bytes = (\d+)", text)[1])
    extra = written(saved) - written(idle)
    assert 0 < extra < sector_bytes * 40, extra
    assert written(saved) < len(baseline) and written(saved) % sector_bytes == 0
    sectors = written(saved) // sector_bytes
    pending = None
    for nth in range(1, max(28, sectors + 1) + 1):
        cut, output, _ = execute(baseline, "journal change\nexit\n", f"cut-{nth}", f"persist:{nth}")
        assert "FAIL I/O containment" not in output, (nth, output)
        committed = mkimage._word_at(cut[log_start * sector_bytes:], 2)
        repaired, recovered, _ = execute(cut, "cat /document\nfsck\nexit\n", f"recover-{nth}")
        assert "the disk is sound" in recovered, (nth, recovered)
        tree = mkimage.read_tree(repaired)
        document = do._guest_text(tree, "document")
        assert document in {"old\n", "new\n"}, (nth, document)
        assert do._guest_text(tree, "map") == document, nth
        if committed > 0 and document == "new\n" and pending is None:
            pending = cut
        if "SAVE-ACK" in output: assert document == "new\n", nth
        print(f"ok: journal persistence cut {nth}, {document.strip()}", flush=True)
    assert pending is not None, "matrix must interrupt a committed transaction"
    pending_count = mkimage._word_at(pending[log_start * sector_bytes:], 2)
    assert 0 < pending_count <= tas.generated.isa.JOURNAL_CAPACITY
    # Interrupt each home-sector write, the header clear and the first
    # operation after replay. Larger directories can grow the transaction.
    for nth in range(1, max(8, pending_count + 2) + 1):
        interrupted, _, _ = execute(pending, "exit\n", f"recovery-cut-{nth}", f"persist:{nth}")
        repaired, output, _ = execute(interrupted, "fsck\nexit\n", f"recovery-repeat-{nth}")
        tree = mkimage.read_tree(repaired)
        assert "the disk is sound" in output and do._guest_text(tree, "document") == "new\n", (nth, output)
        assert do._guest_text(tree, "map") == "new\n"
    data_start = (log_start + tas.generated.isa.JOURNAL_DATA_OFFSET) * sector_bytes
    corruptions = [("first-word", data_start, 1), ("middle-word", data_start + 121 * 6, 1),
        ("last-word", data_start + 242 * 6, 1), ("count", log_start * sector_bytes + 12, 1),
        ("header-check", log_start * sector_bytes + 18, 1)]
    count = mkimage._word_at(pending[log_start * sector_bytes:], 2)
    corruptions.append(("false-empty", log_start * sector_bytes + 12, -count))
    for label, at, delta in corruptions:
        damaged = bytearray(pending)
        value = mkimage._word_at(damaged[at:], 0)
        damaged[at:at + 6] = mkimage._words([value + delta])
        after, output, _ = execute(bytes(damaged), "exit\n", "damaged-" + label)
        assert "invalid committed journal" in output, (label, output)
        assert after == bytes(damaged), "validation must precede all home writes"
    print(f"ok: interrupted recovery, damaged-log rejection; small save adds {extra} physical bytes versus {len(baseline)}-byte disk", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
