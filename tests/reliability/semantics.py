"""Compile and execute generated programs on both toolchains against a small
independent integer oracle. No compiler parser, AST, or arithmetic is reused.
"""
from pathlib import Path
import random
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import do


def cases(seed=2701, count=48):
    rng = random.Random(seed)

    def expression(depth):
        if not depth:
            value = rng.randint(-99, 99)
            return f"({value})", value
        left, a = expression(depth - 1)
        right, b = expression(depth - 1)
        op = rng.choice(["+", "-", "*", "/", "%", "call"])
        if op in ("/", "%"):
            b = rng.choice([3, 5, 7, 9])
            right = str(b)
            quotient, remainder = divmod(a, b)
            if 2 * remainder > b:
                quotient += 1
            value = quotient if op == "/" else a - quotient * b
        elif op == "call":
            return f"combine({left}, {right})", 3 * a + b
        else:
            value = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b}[op]()
        return f"({left} {op} {right})", value

    return [expression(3) for _ in range(count)]


def run():
    do.require_conda_env()
    expressions = cases()
    source = "func combine(a, b) -> word { return a * 3 + b }\nfunc main() {\n"
    for expression, _ in expressions:
        source += f'puts("result ") putnum({expression}) puts("\\n")\n'
    # Address-taken locals, nested calls, branches, and loop-carried state.
    source += '''var sum = 0
var i = -9
let p = &sum
while i <= 9 {
    branch i { neg: @p = @p - i zero: @p = @p + 7 pos: @p = @p + i * 3 }
    i = i + 1
}
puts("result ") putnum(sum) puts("\\n")
exit(0)
}
'''
    expected = [str(value) for _, value in expressions] + ["187"]
    runtime = (ROOT / "sw/ulib/urt.t27").read_text(encoding="utf-8")
    storage = (ROOT / "sw/ulib/urt.tasm").read_text(encoding="utf-8")
    pairs = [("/apps/oracle.t27", source), ("/apps/rt.t27", runtime)]
    image = do._guest_disk(["sh", "comp", "asm"],
                           [("oracle.t27", source), ("rt.t27", runtime), ("rt.tasm", storage)])
    tas = do.tas_module()
    asm, memory = tas.assemble_sources([
        ("oracle.tasm", do.tcomp_module().compile_sources(pairs)), ("rt.tasm", storage)],
        origin=tas.generated.isa.PROGRAM_BASE)
    import mkimage
    image = mkimage.install(image, "host-oracle", tas.to_texe(memory, asm.entry()), True)
    script = ("comp /apps/oracle.t27 /apps/rt.t27 oracle.tasm\n"
              "asm oracle.tasm /apps/rt.tasm guest-oracle\n"
              "host-oracle\nguest-oracle\nexit\n")
    output, _ = do._guest_run(image, script, "semantic-oracle")
    (do.BUILD / "semantic-oracle.out").write_text(output, encoding="utf-8")
    got = re.findall(r"^result (-?\d+)\s*$", output, re.M)
    if got != expected * 2:
        print("FAIL independent compiler oracle; see build/semantic-oracle.out")
        print(output[-2000:])
        return 1
    print(f"ok: {len(expected)} independent results on both compilers (seed 2701)")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
