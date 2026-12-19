"""Run movement, combat, inventory and sprite checks in a synthetic T27 guest without a WAD."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def main():
    do.require_conda_env()
    if not do.build_tag:
        do.BUILD = ROOT / "build/doom-motion"
    do.cargo_build_fast()
    tas = do.tas_module()
    import mkimage
    _, paths = do.program_sources("sw/optional/doom")
    fixture = Path(__file__).with_suffix(".t27")
    sources = [p for p in paths if p.suffix == ".t27" and p.name != "main.t27"]
    assembly = do.tcomp_module().compile_sources(
        [(p.as_posix(), p.read_text(encoding="utf-8")) for p in [*sources, fixture]])
    asm, memory = tas.assemble_sources([("motion.tasm", assembly)] +
        [(p.as_posix(), p.read_text(encoding="utf-8")) for p in paths if p.suffix == ".tasm"],
        origin=tas.generated.isa.PROGRAM_BASE)
    image = do._guest_disk(["sh"], [])
    disk = do.BUILD / "motion.timg"
    disk.write_bytes(mkimage.install(image, "motion", tas.to_texe(memory, asm.entry()), True))
    run = subprocess.run([str(do.FAST_CLI), "--rom", str(do.build_rom()), "--disk", str(disk),
                          "--max-steps", "20000000"], input=b" motion\n exit\n",
                         capture_output=True, timeout=60, check=True)
    assert b"motion passed" in run.stdout and b"died:" not in run.stdout, run.stdout
    print("ok: movement, doors, triggers, lifts, exits, objects, inventory, weapons, projectiles, pursuit, damage, packing, animation, rotation and clipping")


if __name__ == "__main__":
    main()
