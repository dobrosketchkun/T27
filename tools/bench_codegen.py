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
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import do


def compare_bodies(asm, executable, bodies, templates):
    """Try the first emitted copy of each function at later link addresses.

    This is a measurement after assembly. The existing assembler supplies
    placement and all symbol values. No production output is changed.
    """
    from tas import image, ternary
    from tas.generated import isa

    field = next(f for f in isa.FORMATS["L"] if f["name"] == "imm")
    if field["lo"] or field["width"] % isa.TRITS_PER_TRYTE:
        raise ValueError("expected a low, whole-tryte address field")
    width = 2 * (field["width"] // isa.TRITS_PER_TRYTE)
    header = executable[:2 * isa.TEXE_HEADER_TRYTES]
    base = image.read_texe_header(header)["LOAD"]
    data = {item.address: tuple(item.data) for item in asm.items if item.data}
    counts = Counter()
    for key, items in bodies.items():
        start = items[0].address
        end = start + len(items) * isa.TRYTES_PER_WORD
        offset = len(header) + 2 * (start - base)
        raw = executable[offset:offset + 2 * (end - start)]
        targets = {}
        addresses = {}
        for i, item in enumerate(items):
            if item.address != start + i * isa.TRYTES_PER_WORD:
                raise ValueError(f"non-contiguous function {key}")
            # A relative branch inside the body is invariant under placement.
            if item.mnemonic == "BR3":
                if any(not start <= asm.labels.get(label, -1) < end for label in item.operands[1:]):
                    raise ValueError(f"non-local branch in {key}")
            if isa.INSNS[item.mnemonic]["format"] != "L":
                continue
            label = item.operands[-1]
            if label not in asm.labels:
                continue
            address = asm.labels[label]
            if start <= address < end:
                target = ("local", address - start)
            elif label.startswith((".str", ".word")):
                # Pool ordinals vary with the other files in the program.
                target = ("string" if label.startswith(".str") else "word", data[address])
            else:
                target = ("symbol", label)
            at = 2 * (item.address - start)
            targets[at] = (item.mnemonic, target)
            addresses[at] = address

        if key not in templates:
            templates[key] = raw, targets
            counts["first"] += len(items)
            continue
        original, symbols = templates[key]
        if symbols != targets or len(original) != len(raw):
            counts["different"] += len(items)
            continue
        trial = bytearray(original)
        patches = Counter()
        for at, address in addresses.items():
            if abs(address) > ternary.max_magnitude(field["width"]):
                raise ValueError(f"address out of range in {key}")
            encoded = image._pack(image._word_trytes(address))[:width]
            if trial[at:at + width] != encoded:
                trial[at:at + width] = encoded
                patches[targets[at][0]] += 1
        if trial != raw:
            counts["different"] += len(items)
        else:
            counts["relocated" if patches else "identical"] += len(items)
            counts.update(patches)
    return counts


def runtime_references(asm, sources, executable, templates):
    """Estimate library code outside the direct symbol graph, without removing any."""
    # tcomp marks each generated function with its name and name.return.
    starts = {pc: name for name, pc in asm.labels.items() if name + ".return" in asm.labels}
    edges = defaultdict(set)
    sizes = Counter()
    bodies = defaultdict(list)
    owner = None
    for item in asm.items:
        if item.address in starts:
            source = sources.get(item.where.rsplit(":", 1)[0], "")
            owner = starts[item.address] if source.startswith(("sw/ulib/", "sw/wlib/")) else None
        if not item.mnemonic or not item.where.rsplit(":", 1)[0].endswith(".t27"):
            owner = None
        if owner:
            sizes[owner] += 1
            bodies[source, owner].append(item)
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
    return {"linkage": compare_bodies(asm, executable, bodies, templates),
            "functions": len(sizes), "instructions": sizes.total(),
            "unreferenced_functions": len(sizes) - len(seen),
            "unreferenced_instructions": sum(n for k, n in sizes.items() if k not in seen)}


def profile_build(directory, sources, timings):
    """Time the real compiler without adding instrumentation to ordinary builds."""
    compiler = do.tcomp_module()
    from tcomp import parser

    parse = parser._parse_for_codegen
    generate = compiler.Generator.function
    per_file = defaultdict(Counter)

    def parse_file(text, filename, *args, **kwargs):
        start = perf_counter()
        tree = parse(text, filename, *args, **kwargs)
        per_file[sources[filename]]["parse_s"] += perf_counter() - start
        return tree

    def function(generator, node):
        start = perf_counter()
        generate(generator, node)
        per_file[sources[node.file]]["functions_s"] += perf_counter() - start

    with patch.object(parser, "_parse_for_codegen", parse_file), patch.object(compiler.Generator, "function", function):
        result = do.build_texe(str(directory), timings=timings)
    timings["source_times"] = per_file
    return result


def generated_data(asm):
    """Count generated storage with and without a directly named reference."""
    labels = {pc: name for name, pc in asm.labels.items()}
    references = {operand for item in asm.items if item.mnemonic for operand in item.operands}
    sizes = defaultdict(Counter)
    owner = None
    for item in asm.items:
        if item.mnemonic or not item.where.rsplit(":", 1)[0].endswith(".gen.tasm"):
            owner = None
            continue
        owner = labels.get(item.address, owner)
        if owner is None:
            continue
        kind = "literals" if owner.startswith((".str", ".word")) else "globals"
        sizes[kind]["trytes"] += item.trytes
        if owner not in references:
            sizes[kind]["unreferenced_trytes"] += item.trytes
    return sizes


def measure(directory, templates):
    name, paths = do.program_sources(str(directory))
    sources = {p.as_posix(): p.relative_to(ROOT).as_posix() for p in paths}
    counts = Counter()
    instructions = Counter()
    timings = {}
    _, executable, asm = profile_build(directory, sources, timings)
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
        "data": generated_data(asm),
        "runtime": runtime_references(asm, sources, executable, templates),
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
    templates = {}
    print("target            texe bytes  instructions  pushes   LDW   STW   JAL   BR3")
    for directory in directories:
        name, result = measure(directory, templates)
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
    linkage = sum((p["runtime"]["linkage"] for p in programs.values()), Counter())
    print(f"Runtime instructions: {linkage['first']:,} first, {linkage['identical']:,} identical, "
          f"{linkage['relocated']:,} relocated, {linkage['different']:,} different")
    print("Patched addresses:", {op: linkage[op] for op in ("LDI", "JAL", "JMP")})
    for kind in ("globals", "literals"):
        data = sum((p["data"][kind] for p in programs.values()), Counter())
        print(f"{kind}: {data['unreferenced_trytes']:,} of {data['trytes']:,} trytes without direct references")
    for phase in ("parse_s", "functions_s"):
        costs = defaultdict(list)
        for program in programs.values():
            for path, times in program["source_times"].items():
                costs[path].append(times[phase])
        total = sum(sum(samples) for samples in costs.values())
        repeated = sum(sum(samples[1:]) for samples in costs.values())
        print(f"{phase}: {repeated:.3f} of {total:.3f} seconds on repeat visits to a source")
    report = {"programs": programs, "shared_sources": shared, "linkage": linkage}
    output.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main()
