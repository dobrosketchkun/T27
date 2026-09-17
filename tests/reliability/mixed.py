"""CPU pressure, quota failures, crashes, datagrams, saves and package changes."""
from pathlib import Path
import os
import socket
import sys
import threading
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do
from run import guest_test

def run():
    do.require_conda_env()
    do.cargo_build_fast()
    cycles = int(os.environ.get("T27_MIXED_CYCLES", "27"))
    if not 1 <= cycles <= 729:
        raise ValueError("T27_MIXED_CYCLES must be 1..729")
    # Reflect physical frames unchanged. Addressing, checksums, datagrams,
    # socket ownership and delivery are all still performed by guest code.
    wire = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    wire.bind(("127.0.0.1", 0))
    wire.settimeout(0.2)
    stop = threading.Event()
    def reflect():
        while not stop.is_set():
            try:
                frame, sender = wire.recvfrom(65535)
                wire.sendto(frame, sender)
            except socket.timeout:
                pass
    worker = threading.Thread(target=reflect)
    worker.start()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        result = guest_test("sw/user/cp", "cp.t27", "mixed", "mixed checks passed",
            extra=f"\nconst MIXED_CYCLES = {cycles}\n", persist=True, programs=("pkg", "cat", "fsck"), timeout=max(180, cycles * 30),
            max_steps=max(2000000000, cycles * 30000000),
            emulator_args=("--net", str(port), "--net-peer", f"127.0.0.1:{wire.getsockname()[1]}", "--net-address", "1"))
        if result:
            return result
    finally:
        stop.set()
        worker.join(timeout=2)
        wire.close()
    image = (do.BUILD / "mixed-after.timg").read_bytes()
    output, tree = do._guest_run(image, "cat /scope/document\nfsck\npkg check stress\nexit\n", "mixed-reboot")
    assert f"cycle {cycles - 1}" in output and "the disk is sound" in output, output
    assert "active package and dependencies are valid" in output, output
    print(f"ok: {cycles} mixed cycles; memory baseline restored; document and package valid after reboot")
    return 0

if __name__ == "__main__":
    raise SystemExit(run())
