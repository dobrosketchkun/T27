"""Measure static code generation across the kernel and installed programs.

Run with no arguments for a clean, isolated build of every target, or pass
program directories for a smaller comparison. Source attribution comes from
the assembler's debug locations. Counts are emitted instructions, not runtime
frequencies. Repeated library code can differ in addresses and branch layout.
"""

from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import do


def runtime_references(asm, sources):
    """Estimate library code outside the direct symbol graph, without removing any."""
    # tcomp marks each generated function with its name and name.return.
    starts = {pc: name for name, pc in asm.labels.items() if name + ".return" in asm.labels}
    edges = defaultdict(set)
    sizes = Counter()
    owner = None
    for item in asm.items:
        if item.address in starts:
            source = sources.get(item.where.rsplit(":", 1)[0], "")
            owner = starts[item.address] if source.startswith(("sw/ulib/", "sw/wlib/")) else None
        if not item.mnemonic or not item.where.rsplit(":", 1)[0].endswith(".t27"):
            owner = None
        if owner:
            sizes[owner] += 1
        # Include all application code, assembly and data as roots. Operand
        # names cover both calls and directly named addresses. Computed
        # targets and arithmetic expressions make this a diagnostic only.
        edges[owner].update(item.operands if item.mnemonic else item.data)
    pending = list(edges[None])
    seen = set()
    while pending:
        name = pending.pop()
        if name in sizes and name not in seen:
            seen.add(name)
            pending.extend(edges[name])
    return {"functions": len(sizes), "instructions": sizes.total(),
            "unreferenced_functions": len(sizes) - len(seen),
            "unreferenced_instructions": sum(n for k, n in sizes.items() if k not in seen)}


def measure(directory):
    name, paths = do.program_sources(str(directory))
    sources = {p.as_posix(): p.relative_to(ROOT).as_posix() for p in paths}
    counts = Counter()
    instructions = Counter()
    timings = {}
    _, executable, asm = do.build_texe(str(directory), timings=timings)
    spills = 0
    for item in asm.items:
        if item.mnemonic is None:
            continue
        counts[item.mnemonic] += 1
        # Split off the line number only. Windows paths contain a drive colon.
        source = sources.get(item.where.rsplit(":", 1)[0], "<generated>")
        instructions[source] += 1
        if (source.endswith(".t27") and item.mnemonic == "STW"
                and item.operands == ["a0", "sp", "0"]):
            spills += 1
    return name, {
        "texe_bytes": len(executable),
        "instructions": counts.total(),
        "opcodes": counts,
        "temporary_pushes": spills,
        "source_instructions": instructions,
        "runtime": runtime_references(asm, sources),
        **timings,
    }


def shared_sources(programs):
    copies = defaultdict(dict)
    for name, program in programs.items():
        for source, count in program["source_instructions"].items():
            if source != "<generated>":
                copies[source][name] = count
    # Count occurrences beyond the largest copy. This measures repetition,
    # not predicted disk savings from a shared library implementation.
    return {source: {"targets": len(sizes), "instructions": sum(sizes.values()),
                     "repeated": sum(sizes.values()) - max(sizes.values())}
            for source, sizes in copies.items() if len(sizes) > 1}


def main():
    do.require_conda_env()
    directories = ([ROOT / arg for arg in sys.argv[1:]] or
                   [ROOT / "sw/kernel", *do.program_dirs()])
    do.BUILD = ROOT / "build" / ("codegen_" + uuid.uuid4().hex[:12])
    do.BUILD.mkdir(parents=True)
    output = do.BUILD / "codegen.json"
    print(output, flush=True)
    programs = {}
    print("target            texe bytes  instructions  pushes   LDW   STW   JAL   BR3")
    for directory in directories:
        name, result = measure(directory)
        if name in programs:
            raise SystemExit(f"duplicate target {name}")
        programs[name] = result
        ops = result["opcodes"]
        print(f"{name:18} {result['texe_bytes']:9} {result['instructions']:13} "
              f"{result['temporary_pushes']:7} " +
              " ".join(f"{ops[op]:5}" for op in ("LDW", "STW", "JAL", "BR3")), flush=True)
    shared = shared_sources(programs)
    total = sum(p["instructions"] for p in programs.values())
    repeated = sum(s["repeated"] for s in shared.values())
    print(f"{repeated:,} of {total:,} instructions attributed to repeated sources")
    runtime = sum(p["runtime"]["instructions"] for p in programs.values())
    unused = sum(p["runtime"]["unreferenced_instructions"] for p in programs.values())
    print(f"{unused:,} of {runtime:,} runtime instructions outside the direct symbol graph")
    output.write_text(json.dumps({"programs": programs, "shared_sources": shared},
                                 indent=2, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main()
