"""Compare the current register plan with loop-weighted scoring on real code.
The experiment compiles both variants in memory; it does not edit the compiler.
"""
from pathlib import Path
import json
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do
do.tcomp_module()
from tcomp import ast
from tcomp.codegen import Generator, compile_sources


def weighted(self, node, counts=None, weight=1):
    if counts is None: counts = {}
    if isinstance(node, ast.While): weight = min(64, weight * 8)
    if isinstance(node, (ast.Name, ast.Let)):
        counts[node.name] = counts.get(node.name, 0) + weight
    if isinstance(node, ast.Assign) and isinstance(node.target, ast.Name):
        counts[node.target.name] = counts.get(node.target.name, 0) + weight
    for value in vars(node).values() if hasattr(node, "__dict__") else []:
        if isinstance(value, ast.Node): weighted(self, value, counts, weight)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, ast.Node): weighted(self, item, counts, weight)
    return counts


def run():
    do.require_conda_env()
    original = Generator.name_uses
    tas = do.tas_module()
    rom = do.build_rom()
    results = {}
    try:
        for target in ["sw/gcd", "sw/crypto"]:
            name, paths = do.program_sources(target)
            variants = {}
            for label, planner in [("baseline", original), ("loop_weighted", weighted)]:
                Generator.name_uses = planner
                assembly = compile_sources([(p.as_posix(), p.read_text(encoding="utf-8"))
                                            for p in paths if p.suffix == ".t27"])
                path = do.BUILD / f"bench-{name}-{label}.tasm"
                path.write_text(assembly, encoding="utf-8")
                assembler, memory = tas.assemble_files([path] + [p for p in paths if p.suffix == ".tasm"],
                                                       origin=tas.generated.isa.PROGRAM_BASE)
                disk = path.with_suffix(".timg")
                disk.write_bytes(tas.to_timg(tas.to_texe(memory, assembler.entry())))
                result = subprocess.run([str(do.FAST_CLI), "--rom", str(rom), "--disk", str(disk),
                    "--stats", "--max-steps", "1000000000"], capture_output=True, timeout=120, check=True)
                steps = int(re.search(rb"(\d+) instructions", result.stderr)[1])
                variants[label] = {"instructions": steps, "stdout": result.stdout.decode()}
            assert variants["baseline"]["stdout"] == variants["loop_weighted"]["stdout"]
            results[name] = {k: v["instructions"] for k, v in variants.items()}
            print(name, results[name], flush=True)
    finally:
        Generator.name_uses = original
    (do.BUILD / "register-experiment.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    run()
