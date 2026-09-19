"""Verify guest P-256 against independent OpenSSL/cryptography fixtures."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    do.BUILD.mkdir(parents=True, exist_ok=True)
    vectors = json.loads(Path(__file__).with_name("p256_vectors.json").read_text())
    source = """var key[64]
var digest[32]
var raw[32]
var r[16]
var s[16]
func nibble(c) -> word { if c <= 57 { return c - 48 } return c - 87 }
func unhex(text, into, n) {
    var i = 0
    while i < n { @(into + i * 3) = nibble(@(text + i * 6)) * 16 + nibble(@(text + i * 6 + 3)) i = i + 1 }
}
func main() { bits_ready()
"""
    expected = []
    for vector in vectors:
        source += f'unhex("{vector["key"]}", key, 64)\n'
        source += f'unhex("{vector["digest"]}", digest, 32)\n'
        source += f'unhex("{vector["r"]}", raw, 32) p256_load(r, raw)\n'
        source += f'unhex("{vector["s"]}", raw, 32) p256_load(s, raw)\n'
        source += 'putnum(p256_verify(key, r, s, digest)) newline()\n'
        expected.append("1")
        source += 'digest[0] = xor8(digest[0], 1) putnum(p256_verify(key, r, s, digest)) newline()\n'
        expected.append("0")
        source += 'digest[0] = xor8(digest[0], 1)\n'
        source += 'p256_modulus(p256_n) p256_zero(raw) p256_sub(s, raw, s) putnum(p256_verify(key, r, s, digest)) newline()\n'
        expected.append("1")
    source += """
    key[0] = xor8(key[0], 1) putnum(p256_verify(key, r, s, digest)) newline()
"""
    source += f'unhex("{vectors[-1]["key"]}", key, 64)\n'
    source += """
    var i = 0 while i < 32 { key[i] = 255 i = i + 1 }
    putnum(p256_verify(key, r, s, digest)) newline()
"""
    source += f'unhex("{vectors[-1]["key"]}", key, 64)\n'
    source += """
    p256_zero(s) putnum(p256_verify(key, r, s, digest)) newline()
    p256_copy(s, p256_n) putnum(p256_verify(key, r, s, digest)) newline()
    p256_zero(s) s[0] = 1 p256_copy(r, p256_n) putnum(p256_verify(key, r, s, digest)) newline()
    // Equal/opposite points exercise the exceptional mixed-addition paths.
    p256_modulus(p256_p) p256_copy(r, p256_gx) p256_copy(s, p256_gy)
    p256_mont(r) p256_mont(s) p256_zero(p256_z)
    p256_point_add(r, s) p256_zero(raw) p256_sub(s, raw, s)
    p256_point_add(r, s) putnum(p256_is_zero(p256_z)) newline()
    p256_point_add(r, s) putnum(p256_is_zero(p256_z)) newline()
}
"""
    expected += ["0"] * 5 + ["1", "0"]
    paths = sorted((ROOT / "sw/clib").glob("*.t27")) + [ROOT / "sw/lib/rt.t27"]
    assembly = do.tcomp_module().compile_sources(
        [(p.as_posix(), p.read_text(encoding="utf-8")) for p in paths] + [("p256-fixture", source)])
    asm_path = do.BUILD / "p256-check.tasm"
    asm_path.write_text(assembly, encoding="utf-8")
    tas = do.tas_module()
    asm, memory = tas.assemble_files([asm_path, ROOT / "sw/lib/rt.tasm"], origin=tas.generated.isa.PROGRAM_BASE)
    disk = do.BUILD / "p256-check.timg"
    disk.write_bytes(tas.to_timg(tas.to_texe(memory, asm.entry())))
    result = subprocess.run([str(do.FAST_CLI), "--rom", str(do.build_rom()), "--disk", str(disk),
        "--max-steps", "4000000000", "--stats"], capture_output=True, timeout=300)
    output = result.stdout.decode().split()
    print("P-256:", output, result.stderr.decode(errors="replace"))
    return int(result.returncode != 0 or output != expected)


if __name__ == "__main__":
    raise SystemExit(run())
