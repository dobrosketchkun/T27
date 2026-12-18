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


def flow_cases():
    """Exercise all signs, skipped arms, early returns and loop exits."""
    for value in range(-7, 8):
        total = 0
        for i in range(value, 5):
            if i < 0:
                continue
            if i == 3:
                break
            total += i + 1
        yield f"flow({value})", total + (10 if value < 0 else 20 if value == 0 else 30)


FAULT = """func divide(x) -> word {
    if x { return 1 }
    return 42 / x
}
func main() { let result = divide(0) }
"""


def check_fault(tas, asm, output, tree):
    import mkimage
    fault, = (item for item in asm.items if item.mnemonic == "DIV")
    assert fault.where == "/apps/fault.t27:3", fault
    names = re.findall(r"^crash \d+ pid \d+ (\S+)$", output, re.M)
    assert names == ["host-fault", "guest-fault"], names
    reports = re.findall(r"^cause (-?\d+) value -?\d+ pc (-?\d+)$", output, re.M)
    assert reports == [(str(tas.generated.isa.CAUSE_DIVIDE_BY_ZERO), str(fault.address))] * 2, reports

    # Guest asm --map v2 stores address ranges followed by path and symbol text.
    raw = tree["fault.map"][1]
    words = [mkimage._word_at(raw, i) for i in range(len(raw) // 6)]
    assert words[0] == 2
    i = 1
    locations = []
    while i < len(words):
        start, end, line, path_len, symbol_len = words[i:i+5]
        i += 5
        assert 0 <= path_len <= 242 and 0 <= symbol_len <= 242
        if start <= fault.address < end:
            path = "".join(map(chr, words[i:i+path_len]))
            symbol = "".join(map(chr, words[i+path_len:i+path_len+symbol_len]))
            locations.append((path, line, symbol))
        i += path_len + symbol_len
    assert i == len(words) and locations == [("/apps/fault.t27", 3, "divide")], locations


def run():
    do.require_conda_env()
    expressions = cases() + list(flow_cases())
    source = '''record Pair { left, right }
record Single { value }
var global_record:Single
func total(p:Pair) -> word { return p.left + p.right }
func combine(a, b) -> word { return a * 3 + b }
var sequence = 0
func stamp(n) -> word { sequence = sequence * 10 + n return n }
func six(a, b, c, d, e, f) -> word { return a + b * 2 + c * 3 + d * 4 + e * 5 + f * 6 }
func indexed(p) -> word {
    p[stamp(1)] = stamp(2)
    @p = stamp(3)
    return p[0] * 10 + p[1]
}
func flow(x) -> word {
    var i = x
    var total = 0
    while i < 5 {
        let current = i
        i = i + 1
        branch current { neg: continue }
        if current == 3 { break } else { total = total + i }
    }
    branch x {
        neg: return total + 10
        zero: return total + 20
        pos: if total { return total + 30 } else { return 30 }
    }
}
func signs(x) -> word {
    return (x < 0) + (x <= 0) * 2 + (x == 0) * 4 + (x != 0) * 8 + (x >= 0) * 16 + (x > 0) * 32
}
func advance(x) -> word {
    var at = x
    at = at + 1
    if at >= 0 { return 0 }
    at = at - 1
    if at <= 0 { return 0 }
    return at
}
func recursive(n) -> word {
    var before = 13
    var a[3]
    var after = 17
    a[0] = n
    a[2] = n * 2
    if n == 0 { return before + after + a[1] }
    let child = recursive(n - 1)
    return before + after + a[0] + a[1] + a[2] + child
}
var unused_words[99]
var addressed_only
func dead_data() {
    unused_words[0] = 777777777
    let discarded = "unreferenced text"
    let shared = "result "
    let wide = 888888888
}
func main() {
'''
    for expression, _ in expressions:
        source += f'puts("result ") putnum({expression}) puts("\\n")\n'
    # Address-taken locals, nested calls, branches, and loop-carried state.
    source += '''puts("result ") putnum(calc::sum(3) + other::sum(3)) puts("\\n")
var counter:calc::Counter
counter.value = 5
puts("result ") putnum(calc::read(counter) + sizeof(calc::Counter)) puts("\\n")
var pairs[3]:Pair
pairs[1].left = 17
pairs[1].right = 25
global_record.value = total(pairs[1])
puts("result ") putnum(global_record.value) puts("\\n")
let alias:Pair = pairs[1]
alias.right = 2
puts("result ") putnum(total(alias) + sizeof(Pair)) puts("\\n")
puts("result ") putnum(pairs[0].left + pairs[2].right) puts("\\n")
puts("result ") putnum(recursive(5)) puts("\\n")
var single[1]
single[0] = 41
puts("result ") putnum(@single + 1) puts("\\n")
var repeated = 0
var round = 0
while round < 3 {
    var scratch[3]
    repeated = repeated + scratch[2]
    scratch[2] = 99
    round = round + 1
}
puts("result ") putnum(repeated) puts("\\n")
var sum = 0
var i = -9
let p = &sum
while i <= 9 {
    branch i { neg: @p = @p - i zero: @p = @p + 7 pos: @p = @p + i * 3 }
    i = i + 1
}
puts("result ") putnum(sum) puts("\\n")
var slots[2]
puts("result ") putnum(indexed(slots)) puts("\\n")
puts("result ") putnum(sequence) puts("\\n")
sequence = 0
let nested = six(stamp(1), 2, stamp(3), combine(stamp(4), stamp(5)), 6, stamp(7))
puts("result ") putnum(nested) puts("\\n")
if sequence == 0 && stamp(8) { exit(8) }
if sequence != 0 || stamp(9) { puts("result ") putnum(sequence) puts("\\n") }
let only_pointer = &addressed_only
@only_pointer = 888888888
puts("result ") putnum(@only_pointer) puts("\\n")
let largest = 3812798742493
puts("result ") putnum(signs(0 - largest)) puts("\\n")
puts("result ") putnum(signs(0)) puts("\\n")
puts("result ") putnum(signs(largest)) puts("\\n")
puts("result ") putnum(advance(largest)) puts("\\n")
exit(0)
}
'''
    expected = [str(value) for _, value in expressions] + ["26", "6", "42", "21", "0", "225", "42", "0", "187"]
    expected += ["32", "123", str(1 + 4 + 9 + 4 * (3 * 4 + 5) + 30 + 42), "13457",
                 "888888888", "11", "22", "56", str((3**27 - 1) // 2)]
    runtime = (ROOT / "sw/ulib/urt.t27").read_text(encoding="utf-8")
    storage = (ROOT / "sw/ulib/urt.tasm").read_text(encoding="utf-8")
    modules = [("/apps/calc.t27", '''module calc
const BASE = 10
record Counter { value }
func read(p:Counter) -> word { return p.value }
func sum(n) -> word { if n == 0 { return calc::BASE } return n + calc::sum(n - 1) }
'''), ("/apps/other.t27", '''module other
const BASE = 7
func sum(n) -> word { return n + other::BASE }
''')]
    source += "\nfunc dead_a() { dead_b() } func dead_b() { dead_a() }\n"
    # Exercise module state and source locations beyond the old 32-file
    # limit on both compilers, independently of the kernel's file count.
    modules = [(f"/apps/m{i}", f"module m{i}\nconst BASE = {i}\n") for i in range(32)] + modules
    pairs = modules + [("/apps/oracle.t27", source), ("/apps/rt.t27", runtime)]
    invalid = [
        "func main() { var a[0] }",
        "func main() { var a[1] a = 2 }",
        "func main() { var a[88560] var b = 1 }",
        "record R {}", "record R { x, x }",
        "record R { x } record R { y }", "var p:Missing",
        "record R { x } func main() { var p:R p.y = 1 }",
        "record R { x } func main() { let p = 0 p.x = 1 }",
        "record R { x } var p:R = 2",
        "var x var x", "const X = 1 const X = 2", "var x func x() {}",
        "func main() { return 1 }", "func f() -> word { return; }",
        "func f() {} func main() { let x = f() }",
    ]
    invalid.append("func main() {} func unused() { missing() }")
    # An inline assembly line larger than two output blocks, followed by
    # enough instructions to force the enclosing branch out of range.
    body = ";" + "abcdefgh" * 17000 + r"\nnop" * 400
    wide = 'func main() { var flag = 0 if flag { asm "' + body + '" } }'
    callback = 'func main() { asm "call helper" } func helper() {}'
    image = do._guest_disk(["sh", "comp", "asm", "crashes"],
                           [("fault.t27", FAULT), ("oracle.t27", source), ("rt.t27", runtime), ("rt.tasm", storage),
                            ("callback.t27", callback), ("wide.t27", wide)]
                           + [(name[6:], text) for name, text in modules]
                           + [(f"bad{i}.t27", text) for i, text in enumerate(invalid)])
    tas = do.tas_module()
    asm, memory = tas.assemble_sources([
        ("oracle.tasm", do.tcomp_module().compile_sources(pairs, prune=True)), ("rt.tasm", storage)],
        origin=tas.generated.isa.PROGRAM_BASE)
    import mkimage
    image = mkimage.install(image, "host-oracle", tas.to_texe(memory, asm.entry()), True)
    fault_code = do.tcomp_module().compile_sources([("/apps/fault.t27", FAULT)])
    fault_asm, fault_memory = tas.assemble_sources(
        [("fault.tasm", fault_code), ("rt.tasm", storage)], origin=tas.generated.isa.PROGRAM_BASE)
    image = mkimage.install(image, "host-fault", tas.to_texe(fault_memory, fault_asm.entry()), True)
    script = "".join(f"comp --prune /apps/bad{i}.t27 bad{i}.tasm\n" for i in range(len(invalid)))
    script += "comp --prune /apps/callback.t27 callback.tasm\n"
    script += "comp /apps/wide.t27 wide.tasm\n"
    inputs = " ".join(path for path, _ in pairs)
    script += (f"comp {inputs} oracle.tasm\n"
              f"comp --prune {inputs} small.tasm\n"
              "asm small.tasm /apps/rt.tasm guest-oracle\n"
              "host-oracle\nguest-oracle\n"
              "comp /apps/fault.t27 fault.tasm\n"
              "asm --map fault.map fault.tasm /apps/rt.tasm guest-fault\n"
              "host-fault\ncrashes\nguest-fault\ncrashes\nexit\n")
    output, tree = do._guest_run(image, script, "semantic-oracle")
    assert do._guest_text(tree, "fault.tasm") == fault_code
    check_fault(tas, fault_asm, output, tree)
    for i in range(len(invalid)):
        if f"comp: /apps/bad{i}.t27:" not in output:
            print(f"FAIL guest compiler did not reject invalid program {i}")
            print(output[-3000:])
            return 1
    if do._guest_text(tree, "oracle.tasm") != do.tcomp_module().compile_sources(pairs):
        print("FAIL host/guest assembly differs for semantic oracle")
        return 1
    wide_code = do.tcomp_module().compile_sources([("/apps/wide.t27", wide)])
    assert ".far" in wide_code and do._guest_text(tree, "wide.tasm") == wide_code
    callback_code = do._guest_text(tree, "callback.tasm")
    if "helper:" not in callback_code or callback_code != do.tcomp_module().compile_sources(
            [("/apps/callback.t27", callback)], prune=True):
        print("FAIL inline assembly callback lost")
        return 1
    small = do._guest_text(tree, "small.tasm")
    removed = ("dead_a:", "unused_words:", "unreferenced text", "777777777")
    if any(value in small for value in removed) or small != do.tcomp_module().compile_sources(pairs, prune=True):
        print("FAIL pruned host/guest assembly or unused recursion")
        return 1
    (do.BUILD / "semantic-oracle.out").write_text(output, encoding="utf-8")
    got = re.findall(r"^result (-?\d+)\s*$", output, re.M)
    if got != expected * 2:
        print("FAIL independent compiler oracle; see build/semantic-oracle.out")
        print(output[-2000:])
        return 1
    print(f"ok: {len(expected)} independent results on both compilers (seed 2701), "
          f"{len(invalid)} guest rejection cases, matching trap PCs and source locations")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
