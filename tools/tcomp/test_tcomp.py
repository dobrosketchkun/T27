"""Tests for the compiler.

Behaviour is checked end to end by the conformance suite, which compiles a
program, boots it and compares the output. These cover the parts a running
program cannot show: that errors are caught, reported with a location, and
that the pieces of the language mean what they should.
"""

from __future__ import annotations

import pytest

from .codegen import CompileError, compile_source, compile_sources
from .lexer import LexError, tokenize
from .parser import ParseError, parse
from . import ast


def kinds(source: str) -> list[tuple[str, str]]:
    return [(t.kind, t.text) for t in tokenize(source) if t.kind != "eof"]


def compile_ok(source: str) -> str:
    return compile_source(source, "<test>")


@pytest.mark.parametrize("declaration", ["var a[0]", "var a[-1]", "let a[3]", "var a[88561]"])
def test_invalid_local_array(declaration):
    with pytest.raises(ParseError, match="local arrays"):
        compile_ok(f"func main() {{ {declaration} }}")


def test_local_array_address_cannot_be_reassigned():
    with pytest.raises(CompileError, match="array"):
        compile_ok("func main() { var a[1] a = 2 }")


def test_largest_frame_keeps_header_in_range():
    code = compile_ok("func main() { var a[88560] }")
    for instruction in ("addi  sp, sp, -265686", "stw   ra, sp, 265683",
                        "stw   fp, sp, 265680", "addi  fp, sp, 265680",
                        "ldw   fp, sp, 265680", "ldw   ra, sp, 265683",
                        "addi  sp, sp, 265686"):
        assert instruction in code


def test_inline_stack_adjustment_restores_sp_only_in_that_function():
    code = compile_ok('func adjust() { var a[2] asm "addi sp, sp, -3" } func main() { adjust() }')
    assert "mov   sp, fp" in code.split("adjust.return:")[1].split("main:")[0]
    assert code.count("mov   sp, fp") == 1


def test_local_arrays_cannot_overflow_frame_immediates():
    with pytest.raises(CompileError, match="frame"):
        compile_ok("func main() { var a[88560] var b = 1 }")


@pytest.mark.parametrize("source", [
    "record R {}", "record R { x, x }", "record R { x } record R { y }",
    "var p:Missing", "record R { x } func main() { var p:R p.y = 1 }",
    "record R { x } func main() { let p = 0 p.x = 1 }",
    "record R { x } var p:R = 2",
])
def test_invalid_records(source):
    with pytest.raises(ParseError):
        compile_ok(source)


def test_record_layout_shared_across_source_files():
    compile_sources([("a", "record R { x, y }"),
                     ("b", "func f(p:R) -> word { return p.y }"),
                     ("c", "func main() { var p:R p.y = 7 f(p) }")])


def test_namespaces_separate_members_and_constants():
    compile_sources([
        ("a", "module a const N = 3 func f() -> word { return a::N }"),
        ("b", "module b const N = 4 func f() -> word { return b::N }"),
        ("c", "var buffer[a::N + b::N] func main() { buffer[0] = a::f() + b::f() }"),
    ])


@pytest.mark.parametrize("source", [
    "var x var x", "const X = 1 const X = 2", "var x func x() {}",
    "func main() { return 1 }", "func f() -> word { return; }",
    "func f() {} func main() { let x = f() }",
])
def test_declaration_and_result_checks(source):
    with pytest.raises(CompileError):
        compile_ok(source)


# ─── lexer ─────────────────────────────────────────────────────────────────


def test_numbers_come_in_three_notations():
    tokens = [t.value for t in tokenize("42 0t+-- 'A'") if t.kind == "number"]
    assert tokens == [42, 5, 65]


def test_a_minus_is_a_sign_or_an_operator_depending_on_context():
    # `a - 1` subtracts; `(-1)` and `= -1` are negative literals.
    assert ("op", "-") in kinds("a - 1")
    assert ("number", "-1") in kinds("x = -1")


def test_comments_and_strings():
    assert kinds("// gone\n1") == [("number", "1")]
    tokens = tokenize('"hi\\n"')
    assert tokens[0].value == "hi\n"


def test_tritwise_operators_are_words_not_punctuation():
    assert ("op", "consensus") in kinds("a consensus b")


def test_an_unterminated_string_is_reported():
    with pytest.raises(LexError, match="unterminated"):
        tokenize('"oops')


def test_an_unknown_escape_is_reported():
    with pytest.raises(LexError, match="unknown escape"):
        tokenize('"\\q"')


# ─── parser ────────────────────────────────────────────────────────────────


def test_precedence_binds_multiplication_tighter_than_addition():
    tree = parse("func main() { let x = 1 + 2 * 3 }", "<test>")
    let = tree.declarations[0].body[0]
    assert let.value.op == "+"
    assert let.value.right.op == "*"


def test_comparisons_bind_looser_than_arithmetic():
    tree = parse("func main() { let x = a + 1 < b }", "<test>")
    assert tree.declarations[0].body[0].value.op == "<"


def test_branch_arms_may_come_in_any_order_and_be_omitted():
    tree = parse(
        "func main() { branch x { pos: return 1 neg: return -1 } }", "<test>"
    )
    branch = tree.declarations[0].body[0]
    assert isinstance(branch, ast.Branch)
    assert branch.zero == []
    assert branch.negative and branch.positive


def test_a_branch_cannot_repeat_an_arm():
    with pytest.raises(ParseError, match="two neg arms"):
        parse("func main() { branch x { neg: return 1 neg: return 2 } }", "<test>")


def test_else_if_chains():
    tree = parse("func main() { if a { } else if b { } else { } }", "<test>")
    outer = tree.declarations[0].body[0]
    assert isinstance(outer.otherwise[0], ast.If)


def test_every_node_records_the_file_it_came_from():
    tree = parse("func main() { let x = 1 }", "prog.t27")
    assert tree.declarations[0].body[0].file == "prog.t27"


def test_a_parse_error_carries_a_location():
    with pytest.raises(ParseError, match="prog.t27:2"):
        parse("func main() {\n  let = 3\n}", "prog.t27")


# ─── codegen ───────────────────────────────────────────────────────────────


def test_a_program_gets_an_entry_sequence_and_a_library_does_not():
    assert "_start" in compile_ok("func main() { }")
    assert "_start" not in compile_ok("func helper() -> word { return 1 }")


def test_generated_code_points_back_at_the_source():
    assembly = compile_ok("func main() {\n    let x = 1\n}")
    assert '.line "<test>", 2' in assembly


def test_a_branch_becomes_one_three_way_instruction():
    assembly = compile_ok(
        "func main() { let x = 1\n branch x { neg: return zero: return pos: return } }"
    )
    assert assembly.count("br3") == 1, "one BR3, not a chain of comparisons"


def test_only_final_return_falls_into_epilogue():
    code = compile_ok("func main() { var x = 1 x = x + 1 if x { return } else { "
                      "branch x { neg: return zero: return pos: return } } }")
    assert code.count("j     main.return") == 3
    assert code.count("br3   s0,") == 2
    assert "j     .endif" not in code
    assert "j     .endbranch" not in code


def test_loop_exits_skip_redundant_jumps():
    code = compile_ok("func main() { while 1 { if 1 { continue } else { return } break } }")
    assert code.count("j     .while") == 1
    assert code.count("j     .endwhile") == 1
    assert "j     .endif" not in code
    assert "j     main.return" in code


def test_return_before_unreachable_statement_still_validates_it():
    with pytest.raises(CompileError, match="break"):
        compile_ok("func main() { return; break }")


def test_a_comparison_in_a_condition_uses_cmp_and_br3():
    assembly = compile_ok("func main() { let a = 1\n let b = 2\n if a < b { } }")
    assert "cmp" in assembly and "br3" in assembly


@pytest.mark.parametrize("op", ["==", "!=", "<", ">", "<=", ">="])
def test_zero_comparison_branches_on_operand_sign(op):
    assembly = compile_ok(f"const ZERO = 0\nfunc f(x) -> word {{ if x {op} ZERO {{ return 2 }} return x {op} 0 }}")
    assert "cmp   " not in assembly and assembly.count("br3   ") == 2
    shadowed = compile_ok(f"const ZERO = 0\nfunc f(x, ZERO) -> word {{ return x {op} ZERO }}")
    assert "cmp   " in shadowed


def test_zero_offsets_keep_the_load_and_store():
    assembly = compile_ok("func f(p) -> word { p[0] = 7 return p[0] + 0 }")
    assert "addi  a0, a0, 0" not in assembly
    assert "addi  t0, a0, 0" not in assembly
    assert "stw   t0, a0, 0" in assembly
    assert "ldw   a0, a0, 0" in assembly


def test_saved_operands_are_read_directly_and_keep_source_locations():
    assembly = compile_ok("""func f(x, y) -> word {
        if x < y { return x + y }
        return x - y + x - y
    }""")
    assert "cmp   a0, s0, s1" in assembly
    assert "add   a0, s0, s1" in assembly
    assert "sub   a0, s0, s1" in assembly
    assert '.line "<test>", 3' in assembly
    assert "mov   t0, s" not in assembly


def test_later_register_local_does_not_hide_its_initializer():
    assembly = compile_ok("""const BASE = 42
    func f(x) -> word {
        let BASE = BASE + x
        return BASE + BASE + BASE + BASE
    }""")
    assert "li    a0, 42" in assembly
    assert "add   a0, s0, s0" in assembly


def test_indexing_preserves_saved_base_and_updates_loop_counter_in_place():
    assembly = compile_ok("""func f(p, i) -> word {
        var j = i
        while j < i { j = j + 1 p[j] = p[i] }
        return p[i] + p[j]
    }""")
    assert "addi  s0, s0, 1" in assembly
    assert "shfi  t0, s0, 1" in assembly
    assert "shfi  t0, s2, 1" in assembly
    assert assembly.count("add   a0, s1, t0") == 4


def test_saved_pointer_survives_a_call_in_index_or_value():
    assembly = compile_ok("""func g() -> word { return 1 }
    func f(p) -> word {
        p[0] = g()
        @p = g()
        return p[g()] + p[0]
    }""")
    body = assembly[assembly.index("f:") :]
    assert body.count("stw   a0, s0, 0") == 2
    assert "add   a0, s0, a0" in body
    assert "ldw   a0, s0, 0" in body


def test_a_right_shift_is_a_left_shift_by_a_negated_amount():
    # One shift instruction exists; the sign of the amount picks the direction.
    assembly = compile_ok("func main() { let a = 9\n let b = 2\n let x = a >> b }")
    assert "neg" in assembly and "shf" in assembly


def test_spec_constants_are_available_without_declaration():
    assembly = compile_ok("func main() { @SERIAL_DATA = 65 }")
    assert "-1" in assembly, "SERIAL_DATA resolved from spec/"


def test_an_array_names_its_address_and_a_scalar_its_value():
    assembly = compile_ok("var counter = 0\nvar table[4]\nfunc main() { let a = table\n let b = counter }")
    assert "li    a0, table" in assembly
    assert "li    t0, counter" in assembly and "ldw   a0, t0, 0" in assembly


def test_files_compile_as_one_unit():
    assembly = compile_sources(
        [
            ("lib.t27", "func helper() -> word { return 7 }"),
            ("main.t27", "func main() { helper() }"),
        ]
    )
    assert "call  helper" in assembly
    assert '.line "lib.t27"' in assembly and '.line "main.t27"' in assembly


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("func main() { nowhere() }", "not defined"),
        ("func main() { let x = mystery }", "not defined"),
        ("func f(a) { }\nfunc main() { f(1, 2) }", "takes 1 argument"),
        ("func main() { let x = 1\n x = 2 }", "use `var`"),
        ("func main() { break }", "break outside a loop"),
        ("func main() { continue }", "continue outside a loop"),
        ("var t[4]\nfunc main() { t = 1 }", "is an array"),
        ("func f(a,b,c,d,e,g,h) { }\nfunc main() { }", "at most six"),
    ],
)
def test_errors_are_caught_with_a_location(source, message):
    with pytest.raises(CompileError, match=message):
        compile_ok(source)


def test_a_wide_constant_comes_from_memory():
    # LDI reaches ±193,710,244; anything larger needs a load.
    assembly = compile_ok("func main() { let x = 3812798742493 }")
    assert ".word 3812798742493" in assembly
    assert "ldw" in assembly


def test_arguments_survive_a_nested_call():
    assembly = compile_ok("func f(a, b) -> word { return a }\nfunc main() { f(1, f(2, 3)) }")
    body = assembly[assembly.index("main:") :]
    assert "stw   a0, sp, 0" not in body
    assert body.index("call  f") < body.index("mov   a1, a0") < body.rindex("li    a0, 1")


def test_nested_results_spill_only_before_another_call():
    assembly = compile_ok("func f(a, b) -> word { return a }\nfunc main() { f(f(1,2), f(3,4)) }")
    body = assembly[assembly.index("main:") :]
    assert body.count("stw   a0, sp, 0") == 1
    assert body.index("mov   a1, a0") < body.index("ldw   a0, sp, 0") < body.rindex("call  f")


def test_syscall_keeps_early_reads_and_loads_plain_suffix_in_place():
    assembly = compile_ok("""var x = 1
    func change() -> word { x = 2 return x }
    func main() { syscall(SYS_WRITE, x, change(), 3) }""")
    body = assembly[assembly.index("main:") :]
    assert body.count("stw   a0, sp, 0") == 1
    assert body.index("stw   a0, sp, 0") < body.index("call  change") < body.index("mov   a1, a0")
    assert body.index("li    a2, 3") < body.index("trap  ")
    assert "ldw   a2, sp" not in body


def test_a_plain_argument_needs_no_stack():
    assembly = compile_ok("func f(a, b) -> word { return a }\nfunc main() { f(1, 2) }")
    body = assembly[assembly.index("main:") :]
    assert "stw   a0, sp, 0" not in body, "there is nothing to stash"

# ─── branches that cannot reach ────────────────────────────────────────────


def long_body(statements: int) -> str:
    """A function whose body is far longer than a branch can jump across."""
    work = "\n".join(f"        n = n + {i % 3 + 1}" for i in range(statements))
    return f"func main() {{\n    var n = 0\n    if n == 0 {{\n{work}\n    }}\n}}"


def test_a_branch_over_a_long_body_goes_by_way_of_a_jump():
    # Six trits of offset reach 364 words. Past that the branch goes to a jump
    # standing beside it, and the jump -- eighteen trits -- goes the rest of
    # the way. The proof that the offsets now fit is that tas encodes them:
    # it refuses anything that does not.
    from tas import assemble_sources
    from tas.generated import isa

    assembly = compile_ok(long_body(500))
    assert ".far" in assembly, "a long branch borrowed a jump"
    branch = next(line for line in assembly.splitlines() if "br3" in line)
    stand_ins = [line for line in assembly.splitlines() if line.startswith(".far")]
    assert len(stand_ins) == 1, "both arms that cannot reach share one jump"
    assert branch.count(stand_ins[0][:-1]) == 2, "and the branch names it twice"
    assemble_sources(
        [("<long>", assembly), ("<stack>", "        .space 300\nstack_top:\n")],
        origin=isa.PROGRAM_BASE,
    )


def test_a_branch_that_reaches_costs_nothing():
    assembly = compile_ok(long_body(20))
    assert ".far" not in assembly


def test_prune_follows_calls_in_arguments_and_recursive_components():
    unit = [("calls", """
func first(n) -> word { if n == 0 { return 1 } return second(n - 1) }
func dead() { other() }
func other() { dead() }
func second(n) -> word { return first(n) }
func use(x) {}
func main() { use(first(5)) }
""")]
    all_code = compile_sources(unit)
    code = compile_sources(unit, prune=True)
    for name in ("first", "second", "use", "main"):
        assert f"\n{name}:\n" in code
    for name in ("dead", "other"):
        assert f"\n{name}:\n" in all_code
        assert f"\n{name}:\n" not in code
        assert f"{name}.return" not in code


def test_prune_preserves_debug_locations_and_library_exports():
    library = [("lib", 'func unused() { let s = "saved" } func kept() {}')]
    assert compile_sources(library, prune=True) == compile_sources(library)
    code = compile_sources(library + [("app", "func main() { kept() }")], prune=True)
    assert '        .line "lib", 1\nkept:' in code
    assert "unused:" not in code
    assert ".str0:" not in code


def test_prune_keeps_data_used_by_later_functions():
    source = """
var unused[81]
var written
var addressed
var read = 7
func removed() {
    unused[0] = 999999999
    let a = "drop"
    let b = "share"
    let c = 888888888
}
func main() {
    written = 888888888
    let p = &addressed
    @p = read
    let s = "share"
}
"""
    code = compile_sources([("data", source)], prune=True)
    for label in ("written", "addressed", "read"):
        assert f"\n{label}:\n" in code
    assert "unused:" not in code and "999999999" not in code and "drop" not in code
    assert code.count('.string "share"') == code.count(".word 888888888") == 1


def test_prune_still_checks_unreachable_bodies():
    with pytest.raises(CompileError, match="missing"):
        compile_sources([("bad", "func main() {} func dead() { missing() }")], prune=True)


def test_prune_keeps_possible_inline_assembly_targets():
    code = compile_sources([("app", 'var indirect func main() { asm "call helper" } func helper() {}')],
                           prune=True)
    assert "\nhelper:\n" in code and "\nindirect:\n" in code


def test_prune_cli_combines_multiple_sources(tmp_path):
    from .__main__ import main

    app, lib, out = (tmp_path / name for name in ("app.t27", "lib.t27", "out.tasm"))
    app.write_text("func main() { used() }", encoding="utf-8")
    lib.write_text("func used() {} func extra() {}", encoding="utf-8")
    args = [str(app), str(lib), "-o", str(out)]
    assert main(args) == 0
    assert "extra:" in out.read_text(encoding="utf-8")
    assert main(["--prune", *args]) == 0
    code = out.read_text(encoding="utf-8")
    assert "used:" in code and "extra:" not in code


def test_reused_files_respect_current_constants_and_source_edits():
    unit = ("lib", "var data[SIZE]")
    assert ".space 3" in compile_sources([("a", "const SIZE = 3"), unit])
    assert ".space 8" in compile_sources([("b", "const SIZE = 8"), unit])
    assert ".space 5" in compile_sources([("lib", "var data[5]")])
    with pytest.raises(ParseError, match="lib"):
        compile_sources([unit])


def test_reused_files_replay_declarations_and_check_missing_names(monkeypatch):
    from . import parser

    seen = []
    original = parser.parse

    def count(text, filename, *args):
        seen.append(filename)
        return original(text, filename, *args)

    monkeypatch.setattr(parser, "parse", count)
    shared = ("shape", "record Pair { x, y } const N = 7 var p:Pair")
    first = compile_sources([shared, ("use", "var values[N] func main() { p.y = 1 }")])
    second = compile_sources([shared, ("use", "var values[N] func main() { p.x = 2 }")])
    assert ".space 7" in first and ".space 7" in second
    assert seen.count("shape") == 1
    with pytest.raises(ParseError, match="duplicate record"):
        compile_sources([("early", "record Pair { a }"), shared])


def test_reused_file_rechecks_bindings_and_record_layout():
    use = ("field", "func main() { p.y = 1 }")
    compile_sources([("one", "record R { x, y } var p:R"), use])
    with pytest.raises(ParseError):
        compile_sources([("two", "record R { x, z } var p:R"), use])
    with pytest.raises(ParseError):
        compile_sources([("three", "record R { x, y } var p"), use])


def test_function_analysis_reused_but_constants_and_calls_rechecked(monkeypatch):
    from . import codegen

    original = codegen.local_facts
    visits = []

    def analyze(node):
        visits.append(node.name)
        return original(node)

    monkeypatch.setattr(codegen, "local_facts", analyze)
    lib = ("reused", "func load_value() -> word { return plus(VALUE) }")
    one = ("a", "const VALUE = 25 func plus(n) -> word { return n }")
    two = ("b", "const VALUE = 37 func plus(n) -> word { return n }")
    assert "a0, 25" in compile_sources([one, lib])
    assert "a0, 37" in compile_sources([two, lib])
    assert visits.count("load_value") == 1
    bad = ("b", "const VALUE = 37 func plus() -> word { return 0 }")
    with pytest.raises(CompileError, match="argument"):
        compile_sources([bad, lib])


def test_cached_frame_tracks_array_sizes_and_address_taken_locals():
    lib = ("frame", "func frame() { var a[SIZE] var v = 1 let p = &v @p = a[0] }")
    for size in (3, 8, 3):
        code = compile_sources([("constants", f"const SIZE = {size}"), lib])
        assert f";@var 1 frame v fp {-3 * (size + 1)}" in code
    edited = ("frame", "func frame() { var v = 1 v = v + v + v }")
    assert ";@var 1 frame v reg" in compile_sources([edited])
