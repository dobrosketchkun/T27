"""One installation: guest development, graphical diagnosis, browsing, update and power loss."""
from pathlib import Path
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do
import development


def run():
    do.require_conda_env()
    do.cargo_build_fast()
    tas = do.tas_module()
    import mkimage
    original_disk = do._guest_disk
    def installation(programs, files):
        names = sorted(set(programs + ["bootctl", "echo", "cat", "runapp", "crashes", "session", "docopen", "term"]))
        tools = [(name, do.build_texe("sw/user/" + name)[1]) for name in names]
        tools += [(name, do.build_texe("sw/app/" + name)[1]) for name in ("write", "files", "browse", "panel")]
        assets = [(name, data) for name, data in do.system_files() if name in ("screen", "ui.font") or name.endswith(".app")]
        image = mkimage.build(do.build_texe("sw/kernel")[1], tools, assets)
        source = do.tcomp_module().compile_sources([("checkpoint.t27",
            'func main() { if sync() < 0 { exit(1) } puts("SESSION-DURABLE\\n") while 1 { yield() } }'),
            ("urt.t27", (ROOT / "sw/ulib/urt.t27").read_text())])
        spin, memory = tas.assemble_sources([("checkpoint.tasm", source),
            ("urt.tasm", (ROOT / "sw/ulib/urt.tasm").read_text())], origin=tas.generated.isa.PROGRAM_BASE)
        return mkimage.install(image, "session-spin", tas.to_texe(memory, spin.entry()), True)
    do._guest_disk = installation
    try:
        assert development.run() == 0
    finally:
        do._guest_disk = original_disk
    disk = do.BUILD / "session-work.timg"
    disk.write_bytes((do.BUILD / "development-reboot-after.timg").read_bytes())
    shot = do.BUILD / "session-diagnostic.ppm"
    # The compiler error opens the real editor at its source location. Repair
    # the source using actual select-all, typing and save events.
    script = ("cd /work\necho func main() { let value = } > main.t27\nproject build\nproject fix\n"
        + "\0" * 700 + "\x01func main() { puts(greeting()) newline() exit(0) }\x13" + "\0" * 100)
    result = subprocess.run([str(do.FAST_GUI), "--rom", str(do.build_rom()), "--disk", str(disk),
        "--disk-out", str(disk), "--frames", "1240", "--screenshot", str(shot), "--mouse", ""],
        input=do.desktop_keys(script).encode(), capture_output=True, timeout=180)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    tree = mkimage.read_tree(disk.read_bytes())
    assert "puts(greeting())" in do._guest_text(tree["work"][1], "main.t27")
    assert "comp: main.t27:" in do._guest_text(tree["work"][1], "build.log")
    from tfont.reader import read
    origin = do.window_origin(2)
    shown = list(read(shot, ROOT / "sw/font/screen.tfont", at=(origin[0]+14, origin[1]+52), size=(13, 1)))
    assert shown == ["func main() {"], shown
    case = next(c for c in do.load_toml(ROOT / "tests/network/cases.toml")["case"] if c.get("kind") == "browse")
    assert do._network_browsed(case, do.build_rom(), disk) == 0
    disk.write_bytes((do.BUILD / "net-browse.timg").read_bytes())
    output, _ = do._guest_run(disk.read_bytes(),
        "cd /work\nproject run\nbootctl prepare session\nbootctl seal session\nbootctl stage session\nexit\n", "session-stage")
    assert "43 inspected" in output and "candidate staged" in output, output
    output, _ = do._guest_run((do.BUILD / "session-stage-after.timg").read_bytes(),
        "bootctl health session\nbootctl confirm\nexit\n", "session-confirm")
    assert "candidate confirmed" in output, output
    disk.write_bytes((do.BUILD / "session-confirm-after.timg").read_bytes())
    proc = subprocess.Popen([str(do.FAST_CLI), "--rom", str(do.build_rom()), "--disk", str(disk),
        "--disk-out", str(disk), "--max-steps", "0"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    ready = threading.Event()
    def collect():
        for line in iter(proc.stdout.readline, b""):
            if line.strip() == b"SESSION-DURABLE": ready.set()
    reader = threading.Thread(target=collect, daemon=True)
    reader.start()
    try:
        proc.stdin.write(b"echo recovered-session > /work/session-note\nsession-spin\n")
        proc.stdin.close()
        assert ready.wait(60), "guest never acknowledged its durable checkpoint"
    finally:
        proc.kill()
        proc.wait(timeout=10)
        reader.join(timeout=5)
        proc.stdout.close()
        proc.stderr.close()
    output, tree = do._guest_run(disk.read_bytes(),
        "cd /work\n./app\ncat session-note\nbootctl status\nfsck\nexit\n", "session-recovered")
    assert "43 inspected" in output and "recovered-session" in output and "the disk is sound" in output, output
    assert "state 0" in output and do._guest_text(tree["work"][1], "session-note") == "recovered-session\n"
    print("ok: one installation survived guest editing, compiler diagnostics, debugging, private TLS browsing, confirmed update and host termination")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
