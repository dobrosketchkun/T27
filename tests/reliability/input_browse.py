"""A real TLS capsule withholds its response while input hits the busy browser."""
from pathlib import Path
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run(image=None):
    do.require_conda_env()
    do.BUILD.mkdir(parents=True, exist_ok=True)
    if image is None:
        do.cargo_build_fast()
        image, _ = do.assemble("sw/kernel")
    do.tas_module()
    from tfont.reader import read
    gate = threading.Event()
    requests = []

    def before_response(request):
        requests.append(request)
        assert gate.wait(120), "input marker never reached the device"

    resolver, _, servers = do._dns_and_greeting("capsule.test", "127.0.0.1", b"")
    page = "20 text/gemini\r\n=> /again Click here\n# Top of page\n" + "Body line\n" * 80
    port, capsule = do._gemini_capsule(page, "p256", before_response=before_response)
    servers += capsule
    script = f"echo 127.0.0.1:{resolver} > /resolver\nrunapp /system/browse gemini://capsule.test:{port}/ &\n"
    script += "\0" * (900 - len(script)) + "~"
    mouse = ["200,246,-"] * 1100
    for i in range(500, 800, 20):
        mouse[i] = "200,246,l"
        mouse[i + 2] = "200,246,-"
        mouse[i + 4] = "200,300,-,-1"
    shot = do.BUILD / "busy-browse.ppm"
    process = subprocess.Popen([str(do.FAST_GUI), "--rom", str(do.build_rom()),
        "--disk", str(image), "--frames", "2600", "--input-trace",
        "--mouse", do.desktop_mouse(";".join(mouse)), "--screenshot", str(shot)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    trace = []

    def watch_input():
        for line in process.stderr:
            trace.append(line)
            if b"input key=126 " in line:
                gate.set()

    watcher = threading.Thread(target=watch_input, daemon=True)
    watcher.start()
    try:
        process.stdin.write(do.desktop_keys(script).encode())
        process.stdin.close()
        process.wait(timeout=400)
        watcher.join(timeout=5)
        (do.BUILD / "busy-browse.trace").write_bytes(b"".join(trace))
        assert process.returncode == 0, b"".join(trace)[-2000:]
        assert gate.is_set() and len(requests) == 1, requests
        text = "\n".join(read(shot, ROOT / "sw/font/screen.tfont", at=(88, 238), size=(30, 3)))
        assert "Click here" in text and "Top of page" in text, text
        print("ok: delayed Gemini response discards stale clicks/scrolls; one fetch and page remains at top", flush=True)
    finally:
        gate.set()
        if process.poll() is None:
            process.kill()
            process.wait()
        for server in servers:
            try:
                server.shutdown()
            except Exception:
                server.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
