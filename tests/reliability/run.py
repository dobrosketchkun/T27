"""Headless tests of real guest application code, linked with a test main."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def editor():
    do.require_conda_env()
    tas = do.tas_module()
    compiler = do.tcomp_module()
    _, paths = do.program_sources("sw/app/write")
    sources = []
    for path in paths:
        if path.suffix == ".t27":
            source = path.read_text(encoding="utf-8")
            if path.name == "f_loop.t27":
                source = source.replace("func main()", "func editor_main()")
            sources.append((path.as_posix(), source))
    fixture = Path(__file__).with_name("editor.t27")
    sources.append((fixture.as_posix(), fixture.read_text(encoding="utf-8")))
    assembly = do.BUILD / "editor-check.tasm"
    assembly.write_text(compiler.compile_sources(sources), encoding="utf-8")
    asm, memory = tas.assemble_files(
        [assembly] + [p for p in paths if p.suffix == ".tasm"],
        origin=tas.generated.isa.PROGRAM_BASE,
    )
    image = do.BUILD / "editor-check.timg"
    # Use a fresh kernel, but only the two programs this fixture needs.
    import mkimage
    _, kernel, _ = do.build_texe("sw/kernel")
    _, shell, _ = do.build_texe("sw/user/sh")
    image.write_bytes(mkimage.build(kernel, [("sh", shell),
        ("editor-check", tas.to_texe(memory, asm.entry()))], []))
    result = subprocess.run(
        [str(do.FAST_CLI), "--rom", str(do.build_rom()), "--disk", str(image),
         "--max-steps", "2000000000"], input=b"editor-check\nexit\n",
        capture_output=True, timeout=180,
    )
    output = result.stdout.decode(errors="replace")
    print(output)
    if result.returncode or "editor checks passed" not in output or "FAIL" in output:
        print(result.stderr.decode(errors="replace"))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(editor())
