"""Freeze the previous user ABI probe; exercise independent header requirements."""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do

def run():
    do.require_conda_env()
    image = do._guest_disk(["sh", "echo"], [])
    tas = do.tas_module()
    isa = tas.generated.isa
    import mkimage
    # This probe uses only the previous ABI's write and exit calls. No current
    # runtime is linked, so the previous-contract test cannot acquire new calls.
    source = """_start: li a0, 1
        li a1, message
        li a2, 15
        trap SYS_WRITE
        li a0, 0
        trap SYS_EXIT
message: .string "prior ABI works"
"""
    asm, memory = tas.assemble_sources([("prior-abi.tasm", source)], origin=isa.PROGRAM_BASE)
    program = tas.to_texe(memory, asm.entry())
    def header(changes):
        value = bytearray(program)
        for field, word in changes.items():
            offset = isa.TEXE_FIELDS[field] * 6
            value[offset:offset + 6] = mkimage._words([word])
        return bytes(value)
    variants = {
        "legacy": dict(VERSION_MINOR=isa.ISA_MIN_MINOR, ABI_MAJOR=0, ABI_MINOR=0, FEATURES=0),
        "prior": dict(ABI_MAJOR=isa.API_MAJOR, ABI_MINOR=0),
        "future": dict(ABI_MINOR=isa.API_MINOR + 1),
        "wrong-major": dict(ABI_MAJOR=isa.API_MAJOR + 1),
        "feature": dict(FEATURES=isa.API_FEATURES + 1),
        "bad-legacy": dict(ABI_MAJOR=0, ABI_MINOR=1),
        "cpu": dict(VERSION_MINOR=isa.VERSION_MINOR + 1),
    }
    for name, changes in variants.items():
        image = mkimage.install(image, name, header(changes), True)
    output, _ = do._guest_run(image, "\n".join(variants) + "\necho compatible-prompt\nexit\n", "compatibility")
    assert output.count("prior ABI works") == 2, output
    assert output.count("unsupported ISA, ABI or required feature") == 5, output
    assert "compatible-prompt" in output, output
    print("ok: legacy and prior ABI run; future ABI, ISA and feature requirements rejected")
    return 0

if __name__ == "__main__":
    raise SystemExit(run())
