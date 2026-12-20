"""Run movement, combat, inventory and sprite checks in a synthetic T27 guest without a WAD."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def compile_fixture(fixture, extra=()):
    """Use the real guest implementation with a test entry point."""
    tas = do.tas_module()
    _, paths = do.program_sources("sw/optional/doom")
    sources = [p for p in paths if p.suffix == ".t27" and p.name != "main.t27"]
    assembly = do.tcomp_module().compile_sources(
        [(p.as_posix(), p.read_text(encoding="utf-8")) for p in [*sources, fixture]] + list(extra))
    asm, memory = tas.assemble_sources([("motion.tasm", assembly)] +
        [(p.as_posix(), p.read_text(encoding="utf-8")) for p in paths if p.suffix == ".tasm"],
        origin=tas.generated.isa.PROGRAM_BASE)
    return tas.to_texe(memory, asm.entry())


def main():
    do.require_conda_env()
    if not do.build_tag:
        do.BUILD = ROOT / "build/doom-motion"
    do.cargo_build_fast()
    do.tas_module()
    import mkimage
    import doom

    radix = 3 ** mkimage.isa.TRITS_PER_TRYTE
    values = [0, 1, radix // 2, radix // 2 + 1, radix - 1, radix, radix**2 // 2,
              radix**2 // 2 + 1, 2**32 - 1, 2**32, 2**40 - 1]
    sample = b"".join(v.to_bytes(5, "little") for v in values)
    for size in range(len(sample) + 1):
        raw = sample[:size]
        expected = [size] + [int.from_bytes(raw[i:i + 5], "little") for i in range(0, size, 5)]
        assert doom.pack(raw) == mkimage._words(expected)
    program = compile_fixture(Path(__file__).with_suffix(".t27"))
    image = do._guest_disk(["sh"], [])
    disk = do.BUILD / "motion.timg"
    disk.write_bytes(mkimage.install(image, "motion", program, True))
    run = subprocess.run([str(do.FAST_CLI), "--rom", str(do.build_rom()), "--disk", str(disk),
                          "--max-steps", "20000000"], input=b" motion\n exit\n",
                         capture_output=True, timeout=60, check=True)
    assert b"motion passed" in run.stdout and b"died:" not in run.stdout, run.stdout
    print("ok: movement, doors, triggers, lifts, exits, objects, inventory, weapons, projectiles, pursuit, damage, packing, animation, rotation and clipping")


if __name__ == "__main__":
    main()
