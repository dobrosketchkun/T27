"""Kill the emulator, without its shutdown writer, at guest I/O checkpoints."""
from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    do.cargo_build_fast()
    image = do._guest_disk(["sh", "cat", "fsck"], [])
    tas = do.tas_module()
    paths = [Path(__file__).with_suffix(".t27"), ROOT / "sw/ulib/urt.t27"]
    assembly = do.tcomp_module().compile_sources([(p.as_posix(), p.read_text(encoding="utf-8")) for p in paths])
    asm, memory = tas.assemble_sources([("powercut.tasm", assembly), ("urt.tasm", (ROOT / "sw/ulib/urt.tasm").read_text())], origin=tas.generated.isa.PROGRAM_BASE)
    import mkimage
    image = mkimage.install(image, "powercut", tas.to_texe(memory, asm.entry()), True)
    rom = do.build_rom()
    cuts = ([(phase, 0) for phase in range(1, 6)]
            + [(6, delay) for delay in (0.001, 0.03, 0.1, 0.2)]
            + [(7, 0), (8, 0)] + [(9, delay) for delay in (0.001, 0.03, 0.1)])
    for phase, delay in cuts:
        label = f"{phase}-{int(delay * 1000)}"
        disk = do.BUILD / f"powercut-{label}.timg"
        disk.write_bytes(image)
        proc = subprocess.Popen([str(do.FAST_CLI), "--rom", str(rom), "--disk", str(disk), "--disk-out", str(disk), "--max-steps", "0"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        ready = threading.Event()
        lines = []
        def collect():
            for line in iter(proc.stdout.readline, b""):
                lines.append(line)
                if line.strip() == b"POWER-CUT-READY":
                    ready.set()
        reader = threading.Thread(target=collect, daemon=True)
        reader.start()
        try:
            proc.stdin.write(f"powercut {phase}\n".encode())
            proc.stdin.flush()
            proc.stdin.close()  # batch consoles drain stdin before booting
            assert ready.wait(30), b"".join(lines)
            if phase in (6, 9):
                time.sleep(delay)  # interrupt during repeated atomic host flushes
        finally:
            proc.kill()
            proc.wait(timeout=10)
            reader.join(timeout=5)
            proc.stdin.close()
            proc.stdout.close()
            proc.stderr.close()
        # A fresh emulator reads only what actually reached the backing file.
        result = subprocess.run([str(do.FAST_CLI), "--rom", str(rom), "--disk", str(disk), "--disk-out", str(disk), "--max-steps", "20000000"], input=b"cat /document\nfsck\nexit\n", capture_output=True, timeout=30)
        output = result.stdout.decode(errors="replace")
        (do.BUILD / f"powercut-{label}.out").write_text(output, encoding="utf-8")
        assert "the disk is sound" in output, output
        actual = mkimage.read_tree(disk.read_bytes())["document"][1]
        values = "".join(chr(mkimage._word_at(actual, i)) for i in range(len(actual)//6))
        allowed = {"new\n"} if phase in (5, 8) else {"old\n", "new\n"} if phase in (6, 9) else {"old\n"}
        assert values in allowed, (phase, values)
        if phase >= 7:
            map_data = mkimage.read_tree(disk.read_bytes())["map"][1]
            map_value = "".join(chr(mkimage._word_at(map_data, i)) for i in range(len(map_data)//6))
            assert map_value == values, (phase, values, map_value)
        print(f"ok: power cut {label}, recovered {values.strip()}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
