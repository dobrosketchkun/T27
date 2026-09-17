"""Headless tests of real guest application code, linked with a test main."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def guest_test(target, original_main, fixture_name, success, extra="", ram=None):
    do.require_conda_env()
    tas = do.tas_module()
    compiler = do.tcomp_module()
    _, paths = do.program_sources(target)
    sources = []
    for path in paths:
        if path.suffix == ".t27":
            source = path.read_text(encoding="utf-8")
            if path.name == original_main:
                source = source.replace("func main()", "func original_main()")
            sources.append((path.as_posix(), source))
    fixture = Path(__file__).with_name(fixture_name + ".t27")
    sources.append((fixture.as_posix(), fixture.read_text(encoding="utf-8") + extra))
    assembly = do.BUILD / (fixture_name + "-check.tasm")
    assembly.write_text(compiler.compile_sources(sources), encoding="utf-8")
    asm, memory = tas.assemble_files(
        [assembly] + [p for p in paths if p.suffix == ".tasm"],
        origin=tas.generated.isa.PROGRAM_BASE,
    )
    image = do.BUILD / (fixture_name + "-check.timg")
    # Use a fresh kernel, but only the two programs this fixture needs.
    import mkimage
    _, kernel, _ = do.build_texe("sw/kernel")
    _, shell, _ = do.build_texe("sw/user/sh")
    image.write_bytes(mkimage.build(kernel, [("sh", shell),
        ("guest-check", tas.to_texe(memory, asm.entry()))], []))
    result = subprocess.run(
        [str(do.FAST_CLI), "--rom", str(do.build_rom()), "--disk", str(image),
         "--max-steps", "2000000000"] + (["--ram", str(ram)] if ram else []), input=b"guest-check\nexit\n",
        capture_output=True, timeout=180,
    )
    output = result.stdout.decode(errors="replace")
    print(output)
    if result.returncode or success not in output or "FAIL" in output:
        print(result.stderr.decode(errors="replace"))
        return 1
    return 0


def editor():
    return guest_test("sw/app/write", "f_loop.t27", "editor", "editor checks passed")


def network():
    import json
    vector = json.loads(Path(__file__).with_name("certificate_vector.json").read_text())
    extra = "\nfunc fixture() {\n"
    for field, into in [("certificate", "tls_cert"), ("signature", "test_sig"), ("transcript", "tls_hash")]:
        value = vector[field]
        extra += f'unhex("{value}", {into}, {len(value)//2})\n'
    extra += f'tls_cert_bytes = {len(vector["certificate"])//2}\n}}\n'
    return guest_test("sw/user/gem", "gem.t27", "network", "network checks passed", extra)


if __name__ == "__main__":
    raise SystemExit(editor() or network()
        or guest_test("sw/app/write", "f_loop.t27", "buffers", "buffer checks passed")
        or guest_test("sw/user/cp", "cp.t27", "files", "file checks passed")
        or guest_test("sw/user/cp", "cp.t27", "replace", "replacement checks passed")
        or guest_test("sw/user/cp", "cp.t27", "authority", "authority and quota checks passed")
        or guest_test("sw/user/grow", "grow.t27", "memory", "memory checks passed")
        or guest_test("sw/user/grow", "grow.t27", "arguments", "argument checks passed")
        or guest_test("sw/user/debug", "debug.t27", "debug", "debugger checks passed")
        or guest_test("sw/user/grow", "grow.t27", "lifecycle", "lifecycle checks passed", ram=4782969))
