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
    for action in ("complete", "stop", "replace", "close"):
        exercise(image, action)
    return 0


def exercise(image, action):
    from tfont.reader import read
    from ui_reader import locate
    gate = threading.Event()
    requests = []

    def before_response(request):
        requests.append(request)
        gate.wait(420)

    resolver, _, servers = do._dns_and_greeting("capsule.test", "127.0.0.1", b"")
    page = "20 text/gemini\r\n=> /again Click here\n# Top of page\n" + "Body line\n" * 80
    port, capsule = do._gemini_capsule(page, "p256", before_response=before_response)
    servers += capsule
    script = f"echo 127.0.0.1:{resolver} > /resolver\n"
    script += f"runapp /system/browse gemini://capsule.test:{port}/ &\n"
    # Allow the guest to finish verifying the TLS handshake. The watcher
    # checks that the server actually has a request before the marker.
    marker = 1550
    script += "\0" * (marker - len(script)) + "~"
    mouse = ["200,246,-"] * (marker + 50)
    for i in range(marker - 300, marker, 20):
        mouse[i] = "200,246,l"
        mouse[i + 2] = "200,246,-"
        mouse[i + 4] = "200,300,-,-1"
    if action in ("stop", "close"):
        point = "646,212" if action == "stop" else "865,136"
        mouse[marker + 20:marker + 25] = [point + ",l"] * 4 + [point + ",-"]
    if action == "replace":
        # Network clients may read the resolver setting in their private scope.
        script += "\0" * 20 + "\x1b[108;5u\x1b[97;5ulocal:/resolver\r"
    mouse.append("1100,650,-")  # Keep the pointer off the text being read.
    shot = do.BUILD / f"busy-browse-{action}.ppm"
    frames = 2600 if action == "complete" else 2000
    process = subprocess.Popen([str(do.FAST_GUI), "--rom", str(do.build_rom()),
        "--disk", str(image), "--frames", str(frames), "--input-trace",
        "--mouse", do.desktop_mouse(";".join(mouse)), "--screenshot", str(shot)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    trace = []
    pending = threading.Event()

    def watch_input():
        for line in process.stderr:
            trace.append(line)
            if b"input key=126 " in line and requests:
                pending.set()
                if action == "complete":
                    gate.set()

    watcher = threading.Thread(target=watch_input, daemon=True)
    watcher.start()
    try:
        process.stdin.write(do.desktop_keys(script).encode())
        process.stdin.close()
        process.wait(timeout=400)
        watcher.join(timeout=5)
        shot.with_suffix(".trace").write_bytes(b"".join(trace))
        assert process.returncode == 0, b"".join(trace)[-2000:]
        assert pending.is_set() and len(requests) == 1, (action, requests)
        text = "\n".join(read(shot, ROOT / "sw/font/screen.tfont", at=(88, 238), size=(30, 3)))
        if action == "complete":
            assert "Click here" in text and "Top of page" in text, text
        elif action == "replace":
            assert f"127.0.0.1:{resolver}" in text, text
        elif action == "stop":
            status = read(shot, ROOT / "sw/font/screen.tfont", at=(88, 656), size=(40, 1))
            assert "Stopped" in "\n".join(status), status
        else:
            assert locate(shot, "Terminal", [0, 60, 1280, 660])
            assert not locate(shot, "Open local", [80, 156, 800, 80])
        print(f"ok: delayed Gemini request, {action}", flush=True)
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


if __name__ == "__main__":
    raise SystemExit(run())
