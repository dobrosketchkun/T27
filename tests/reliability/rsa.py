"""Run guest RSA-PSS against fixtures generated independently by OpenSSL
(through cryptography). Private keys are neither needed nor retained.
"""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def run():
    do.require_conda_env()
    vectors = json.loads(Path(__file__).with_name("rsa_vectors.json").read_text())
    source = '''var modulus[512]
var signature[512]
var digest[32]
func nibble(c) -> word { if c <= 57 { return c - 48 } return c - 87 }
func unhex(s, into, n) {
    var i = 0
    while i < n {
        @(into + i * 3) = nibble(@(s + i * 6)) * 16 + nibble(@(s + i * 6 + 3))
        i = i + 1
    }
}
func main() {
    bits_ready()
'''
    expected = []
    for vector in vectors:
        size = vector["bits"] // 8
        source += f'unhex("{vector["modulus"]}", modulus, {size})\n'
        source += f'sha256("{vector["message"]}", {len(vector["message"])}, digest)\n'
        for field, answer in [("signature", 1), ("wrong_salt", 0)]:
            source += f'unhex("{vector[field]}", signature, {size})\n'
            source += f'putnum(rsa_pss_verify(modulus, {size}, signature, {size}, digest)) newline()\n'
            expected.append(str(answer))
        source += 'signature[0] = xor8(signature[0], 1)\n'
        source += f'putnum(rsa_pss_verify(modulus, {size}, signature, {size}, digest)) newline()\n'
        expected.append("0")
    source += '}\n'
    paths = sorted((ROOT / "sw/clib").glob("*.t27")) + [ROOT / "sw/lib/rt.t27"]
    assembly = do.tcomp_module().compile_sources(
        [(p.as_posix(), p.read_text(encoding="utf-8")) for p in paths] + [("rsa-fixture", source)])
    asm_path = do.BUILD / "rsa-check.tasm"
    asm_path.write_text(assembly, encoding="utf-8")
    tas = do.tas_module()
    asm, memory = tas.assemble_files([asm_path, ROOT / "sw/lib/rt.tasm"],
                                    origin=tas.generated.isa.PROGRAM_BASE)
    disk = do.BUILD / "rsa-check.timg"
    disk.write_bytes(tas.to_timg(tas.to_texe(memory, asm.entry())))
    result = subprocess.run([str(do.FAST_CLI), "--rom", str(do.build_rom()),
        "--disk", str(disk), "--max-steps", "4000000000", "--stats"],
        capture_output=True, timeout=240)
    output = result.stdout.decode().split()
    print("RSA-PSS:", output, result.stderr.decode(errors="replace"))
    return int(result.returncode != 0 or output != expected)


if __name__ == "__main__":
    raise SystemExit(run())
