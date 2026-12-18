"""Compare Write typing with opening the same document for the same frames."""

from collections import Counter, defaultdict
import json
import re

from bench_view import ROOT, do, owners, prepare_profile


TEXT = "the quick brown fox jumps over the lazy dog 0123456789"


def summarize(trace, kernel, editor):
    if not re.search(r"^profile fetches=\d+ dropped=0$", trace, re.M):
        raise ValueError("missing or incomplete GUI profile")
    system, write = owners(kernel), owners(editor)
    roots = defaultdict(Counter)
    for n, pc, root in re.findall(r"^sample count=(\d+) pc=(-?\d+) (?:kernel|user root=(-?\d+))$", trace, re.M):
        roots[root][int(pc)] += int(n)

    def functions(samples, names):
        counts = Counter()
        for pc, n in samples.items():
            counts[names.get(pc, "unmapped")] += n
        return counts

    # Write opens a fresh buffer in both runs and stays open throughout.
    candidates = []
    for root in roots:
        if root:
            counts = functions(roots[root], write)
            if counts["clear_document"] and counts["document_new"]:
                candidates.append(root)
    if len(candidates) != 1:
        raise ValueError(f"ambiguous Write page table {candidates}")
    root, = candidates
    report = {"editor_root": root, "other": sum(v.total() for r, v in roots.items() if r not in ("", root))}
    for name, samples, names, asm in (("kernel", roots[""], system, kernel),
                                       ("write", roots[root], write, editor)):
        counts = functions(samples, names)
        # A compiler temporary push stores a0 at sp immediately after
        # reserving one word. Exclude frame slots and saved registers.
        pushes = Counter()
        previous = None
        for item in asm.items:
            if (item.mnemonic == "STW" and item.operands == ["a0", "sp", "0"]
                    and previous is not None and previous.mnemonic == "ADDI"
                    and previous.operands == ["sp", "sp", "-3"] and samples[item.address]):
                pushes[names[item.address]] += samples[item.address]
            previous = item
        report[name] = dict(counts.most_common())
        report[name + "_pushes"] = dict(pushes.most_common())
    return report


def main():
    prepare_profile("write")
    kernel = do.build_texe("sw/kernel")[2]
    editor = do.build_texe("sw/app/write")[2]
    case, = (c for c in do.load_toml(ROOT / "tests/screen/cases.toml")["case"]
             if c["name"] == "edited in a window")
    commands = "echo first line > story\nwrite story\n" + "\0" * 140
    cases = [dict(case, name=name, type=commands + keys, frames=600,
                  size=[len(expected), 1], screen=expected + "\n")
             for name, keys, expected in (("control", "", "first line"), ("typing", TEXT, TEXT))]
    metrics = {}
    if do.screen_cases(do.BUILD / "rom.bin", do.BUILD / "disk.timg", cases, metrics):
        raise SystemExit("Write screen check failed")
    results = {}
    for name in ("control", "typing"):
        trace = (do.BUILD / f"screen-{name}.profile").read_text(encoding="utf-8")
        results[name] = summarize(trace, kernel, editor)
        results[name]["instructions"] = metrics[name]["instructions"]
        print(name, results[name]["instructions"])
    control, typing = results["control"], results["typing"]
    results["extra_instructions"] = typing["instructions"] - control["instructions"]
    print(len(TEXT), "keys,", results["extra_instructions"], "additional guest instructions")
    for group in ("kernel", "write", "kernel_pushes", "write_pushes"):
        delta = Counter(typing[group])
        delta.subtract(control[group])
        print(group, delta.total(), "additional samples", delta.most_common(6))
    (do.BUILD / "write.json").write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
