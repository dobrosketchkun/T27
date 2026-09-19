"""Current executable headers run; obsolete and unsupported headers are refused."""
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
    source = """_start: li a0, 1
        li a1, message
        li a2, 17
        trap SYS_WRITE
        li a0, 0
        trap SYS_EXIT
message: .string "current ABI works"
"""
    asm, memory = tas.assemble_sources([("current-abi.tasm", source)], origin=isa.PROGRAM_BASE)
    program = tas.to_texe(memory, asm.entry())
    def header(changes):
        value = bytearray(program)
        for field, word in changes.items():
            offset = isa.TEXE_FIELDS[field] * 6
            value[offset:offset + 6] = mkimage._words([word])
        return bytes(value)
    variants = {
        "current": {},
        "old-cpu": dict(VERSION_MINOR=isa.VERSION_MINOR - 1),
        "legacy": dict(ABI_MAJOR=0, ABI_MINOR=0, FEATURES=0),
        "prior": dict(ABI_MAJOR=isa.API_MAJOR - 1, ABI_MINOR=7),
        "future": dict(ABI_MINOR=isa.API_MINOR + 1),
        "wrong-major": dict(ABI_MAJOR=isa.API_MAJOR + 1),
        "feature": dict(FEATURES=isa.API_FEATURES + 1),
        "bad-legacy": dict(ABI_MAJOR=0, ABI_MINOR=1),
        "cpu": dict(VERSION_MINOR=isa.VERSION_MINOR + 1),
    }
    for name, changes in variants.items():
        image = mkimage.install(image, name, header(changes), True)
    output, _ = do._guest_run(image, "\n".join(variants) + "\necho compatible-prompt\nexit\n", "compatibility")
    assert output.count("current ABI works") == 1, output
    assert output.count("unsupported ISA, ABI or required feature") == len(variants) - 1, output
    assert "compatible-prompt" in output, output
    print("ok: current executable runs; obsolete and unsupported requirements rejected")
    return 0

if __name__ == "__main__":
    raise SystemExit(run())
