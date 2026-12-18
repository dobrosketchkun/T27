"""Headless tests of real guest application code, linked with a test main."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def guest_test(target, original_main, fixture_name, success, extra="", ram=None, persist=False, programs=(), emulator_args=(), timeout=180, max_steps=2000000000, populate=None, assembly_files=()):
    do.require_conda_env()
    do.BUILD.mkdir(parents=True, exist_ok=True)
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
        [assembly] + [p for p in paths if p.suffix == ".tasm"] + list(assembly_files),
        origin=tas.generated.isa.PROGRAM_BASE,
    )
    image = do.BUILD / (fixture_name + "-check.timg")
    # Use a fresh kernel, but only the two programs this fixture needs.
    import mkimage
    _, kernel, _ = do.build_texe("sw/kernel")
    _, shell, _ = do.build_texe("sw/user/sh")
    additional = [(name, do.build_texe("sw/user/" + name)[1]) for name in programs]
    tree = mkimage._system_tree([("sh", shell),
        ("guest-check", tas.to_texe(memory, asm.entry()))] + additional, [], {})
    if populate is not None:
        populate(mkimage, tree)
    image.write_bytes(mkimage.build_tree(kernel, tree))
    output_path = do.BUILD / (fixture_name + "-output.log")
    with output_path.open("wb") as output_file:
        result = subprocess.run(
            [str(do.FAST_CLI), "--rom", str(do.build_rom()), "--disk", str(image),
             "--max-steps", str(max_steps)] + (["--ram", str(ram)] if ram else [])
             + (["--disk-out", str(do.BUILD / (fixture_name + "-after.timg"))] if persist else [])
             + list(emulator_args), input=b"guest-check\nexit\n",
            stdout=output_file, stderr=subprocess.PIPE, timeout=timeout,
        )
    output = output_path.read_text(errors="replace")
    print(output)
    # Lifecycle tests deliberately fault child copies of guest-check before
    # reporting success. A fault after that marker is a failed fixture.
    _, marker, tail = output.rpartition(success)
    if result.returncode or not marker or "FAIL" in output or "kernel: guest-check died:" in tail:
        print(result.stderr.decode(errors="replace"))
        return 1
    return 0


def editor():
    return guest_test("sw/app/write", "f_loop.t27", "editor", "editor checks passed")


def network():
    import json
    extra = ""
    for file, function in [("certificate_vector.json", "fixture"), ("certificate_ec_vector.json", "fixture_ec")]:
        vector = json.loads(Path(__file__).with_name(file).read_text())
        extra += f"\nfunc {function}() {{\n"
        for field, into in [("certificate", "tls_cert"), ("signature", "test_sig"), ("transcript", "tls_hash")]:
            value = vector[field]
            extra += f'unhex("{value}", {into}, {len(value)//2})\n'
        extra += f'tls_cert_bytes = {len(vector["certificate"])//2}\n'
        extra += f'test_sig_bytes = {len(vector["signature"])//2}\n}}\n'
    return guest_test("sw/user/gem", "gem.t27", "network", "network checks passed", extra,
                      max_steps=4000000000)



if __name__ == "__main__":
    raise SystemExit(editor() or network()
        or guest_test("sw/app/help", "help.t27", "help", "help checks passed")
        or guest_test("sw/app/launcher", "launcher.t27", "launcher", "launcher checks passed")
        or guest_test("sw/app/browse", "c_main.t27", "field_bounds", "field bounds checks passed")
        or guest_test("sw/app/write", "f_loop.t27", "buffers", "buffer checks passed")
        or guest_test("sw/user/cp", "cp.t27", "files", "file checks passed")
        or guest_test("sw/user/cp", "cp.t27", "copy", "resumable copy checks passed")
        or guest_test("sw/user/fsck", "fsck.t27", "checkwork", "resumable check checks passed")
        or guest_test("sw/user/cp", "cp.t27", "replace", "replacement checks passed")
        or guest_test("sw/user/cp", "cp.t27", "authority", "authority and quota checks passed")
        or guest_test("sw/user/cp", "cp.t27", "diskquota", "disk reserve checks passed")
        or guest_test("sw/user/grow", "grow.t27", "memory", "memory checks passed",
                      assembly_files=(do.KERNEL / "clear.tasm",))
        or guest_test("sw/user/grow", "grow.t27", "damage", "damage checks passed",
                      extra=(do.KERNEL / "damage.t27").read_text(encoding="utf-8"))
        or guest_test("sw/user/grow", "grow.t27", "translate", "translation checks passed",
                      extra=(do.KERNEL / "user_read.t27").read_text(encoding="utf-8"),
                      assembly_files=(do.KERNEL / "translate.tasm", do.KERNEL / "clear.tasm"))
        or guest_test("sw/user/grow", "grow.t27", "arguments", "argument checks passed")
        or guest_test("sw/user/debug", "debug.t27", "debug", "debugger checks passed")
        or guest_test("sw/user/runapp", "runapp.t27", "runapp", "application policy checks passed", programs=("runapp",))
        or guest_test("sw/user/bootctl", "bootctl.t27", "release", "release integrity checks passed")
        or guest_test("sw/user/ps", "ps.t27", "metrics", "process measurement checks passed")
        or guest_test("sw/user/mkimg", "mkimg.t27", "image_manifest", "image manifest checks passed")
        or guest_test("sw/user/grow", "grow.t27", "lifecycle", "lifecycle checks passed", ram=4782969))
