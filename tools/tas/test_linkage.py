"""Cross-check the runtime relocation measurement on small assembled bodies."""

from bench_codegen import runtime_references
from tas import assemble_sources, to_texe
from tas.generated import isa


def measure(templates, *, pad=0, ordinal=0, text="message", reg="a0", callee="report"):
    asm, memory = assemble_sources([("demo.tasm", f"""
        .space {pad}
        .line "lib.t27", 1
    helper:
        li {reg}, .str{ordinal}
        call {callee}
        br3 a0, helper.return, helper.return, helper.return
        j helper.return
    helper.return:
        ret
        .line
    .str{ordinal}:
        .string "{text}"
    report:
    alias:
        halt
    """)], origin=isa.PROGRAM_BASE)
    executable = to_texe(memory, asm.entry())
    return runtime_references(asm, {"lib.t27": "sw/ulib/lib.t27"}, executable, templates)["linkage"]


def test_moving_function_and_renumbering_pool_preserve_relative_branch():
    templates = {}
    assert measure(templates) == {"first": 5}
    assert measure(templates) == {"identical": 5}
    assert measure(templates, pad=9, ordinal=12) == {
        "relocated": 5, "LDI": 1, "JAL": 1, "JMP": 1,
    }


def test_equal_addresses_do_not_hide_different_symbols_or_data():
    templates = {}
    measure(templates)
    assert measure(templates, callee="alias") == {"different": 5}
    assert measure(templates, text="changed") == {"different": 5}
    assert measure(templates, reg="a1", pad=4) == {"different": 5}
