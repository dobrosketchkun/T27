"""Tests for the host-side half of the encoding.

The strongest cross-check is not here: it is the conformance suite, where tas
encodes an image and hw/ decodes it, and hello.tasm only prints if the two
independent implementations agree trit for trit (LAYOUT.md §2).
"""

from __future__ import annotations

import pytest

from . import ternary as t
from .assembler import AsmError, Assembler, assemble_sources, format_symbols
from .image import ImageError, read_texe_header, to_image, to_texe, to_timg
from .generated import isa


def assemble(source: str) -> dict[int, int]:
    return Assembler(source, "<test>").assemble()


def word_at(memory: dict[int, int], address: int) -> int:
    trits: list[int] = []
    for i in range(isa.TRYTES_PER_WORD):
        trits += t.to_trits(memory[address + i], isa.TRITS_PER_TRYTE)
    return t.from_trits(trits)


# ─── ternary ───────────────────────────────────────────────────────────────


def test_word_range_is_symmetric():
    assert t.max_magnitude(isa.TRITS_PER_WORD) == 3_812_798_742_493
    assert t.max_magnitude(isa.TRITS_PER_TRYTE) == 9_841


@pytest.mark.parametrize(
    "value",
    [0, 1, -1, 5, -5, 728, -9_841, 3_812_798_742_493, -3_812_798_742_493],
)
def test_trits_round_trip(value):
    assert t.from_trits(t.to_trits(value, 27)) == value
    assert t.parse_trits(t.format_trits(value)) == value


def test_notation_matches_the_documented_example():
    assert t.format_trits(5) == "0t+--"
    assert t.parse_trits("0t+--") == 5
    assert t.parse_trits("0t+-x") is None


def test_wrapping_is_modular():
    limit = t.max_magnitude(27)
    assert t.wrap(limit + 1, 27) == -limit
    assert t.wrap(-limit - 1, 27) == limit


def test_word_emission_matches_trit_reference():
    assembler = Assembler()
    memory = {}
    for width in range(isa.TRITS_PER_TRYTE, isa.TRITS_PER_WORD + 1, isa.TRITS_PER_TRYTE):
        edge = t.max_magnitude(width)
        for value in (edge - 1, edge, edge + 1, edge * 3 + 2, 0):
            for signed in (value, -value):
                assembler._write_word(memory, 7, signed)
                trits = t.to_trits(signed, isa.TRITS_PER_WORD)
                for i in range(isa.TRYTES_PER_WORD):
                    at = i * isa.TRITS_PER_TRYTE
                    assert memory[7 + i] == t.from_trits(trits[at:at + isa.TRITS_PER_TRYTE])


def test_instruction_fields_do_not_overlap():
    for fields in isa.FORMATS.values():
        occupied = set()
        for field in fields:
            positions = set(range(field["lo"], field["lo"] + field["width"]))
            assert not occupied.intersection(positions)
            assert positions <= set(range(isa.TRITS_PER_WORD))
            occupied.update(positions)


def test_space_clears_overlapping_data_and_preserves_extent():
    memory = assemble(".word 1, 2, 3\n.org 3\n.space 3\n.space 0\n")
    assert set(memory) == set(range(12))
    assert [word_at(memory, at) for at in range(0, 12, 3)] == [1, 0, 0, 0]


def test_negation_flips_every_trit():
    for value in [0, 1, -1, 42, -9_999, 3_812_798_742_493]:
        a = t.to_trits(value, 27)
        b = t.to_trits(-value, 27)
        assert a == [-x for x in b]


# ─── assembler ─────────────────────────────────────────────────────────────


def test_labels_resolve_to_tryte_addresses():
    memory = assemble("start: nop\nnext: nop\nend: halt\n")
    assert len(memory) == 9  # three instructions, three trytes each
    assert word_at(memory, 0) == 0  # NOP is the all-zero word


def test_branch_offsets_are_words_relative_to_the_next_instruction():
    source = """
            br3   r1, back, here, far
    here:   nop
            nop
    far:    halt
    back:   halt
    """
    memory = assemble(source)
    fields = {f["name"]: f for f in isa.FORMATS["B"]}
    word = word_at(memory, 0)
    off = {
        name: t.field(word, fields[name]["lo"], fields[name]["width"])
        for name in ("off_neg", "off_zero", "off_pos")
    }
    assert off["off_zero"] == 0  # `here` is the next instruction
    assert off["off_pos"] == 2  # `far` is two words further on
    assert off["off_neg"] == 3  # `back` is three


def test_device_symbols_come_from_the_spec():
    # Guest code must never spell out an MMIO address (CLAUDE.md).
    memory = assemble("stw r2, r0, SERIAL_DATA\n")
    fields = {f["name"]: f for f in isa.FORMATS["R"]}
    imm = t.field(word_at(memory, 0), fields["imm"]["lo"], fields["imm"]["width"])
    assert imm == isa.SERIAL_DATA == -1


def test_string_is_one_word_per_character_zero_terminated():
    memory = assemble('.string "hi"\n')
    assert word_at(memory, 0) == ord("h")
    assert word_at(memory, 3) == ord("i")
    assert word_at(memory, 6) == 0
    assert len(memory) == 9


def test_string_handles_non_ascii_without_an_encoding_layer():
    memory = assemble('.string "\u044f\U0001f600"\n')
    assert word_at(memory, 0) == 0x44F
    assert word_at(memory, 3) == 0x1F600  # far past any 16-bit unit


def test_org_moves_the_assembly_point():
    memory = assemble(".org 300\nhalt\n")
    assert min(memory) == 300


def test_registers_encode_with_the_spec_bias():
    memory = assemble("add r0, r13, r26\n")
    fields = {f["name"]: f for f in isa.FORMATS["R"]}
    read = lambda n: t.field(word_at(memory, 0), fields[n]["lo"], fields[n]["width"])  # noqa: E731
    assert read("rd") == -isa.REGISTER_BIAS
    assert read("rs1") == 0
    assert read("rs2") == isa.REGISTER_BIAS


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("frobnicate r1, r2\n", "unknown instruction"),
        ("add r1, r2\n", "takes 3 operand"),
        ("ldi r1, nowhere\n", "undefined symbol"),
        ("add r1, 5, r2\n", "expected a register"),
        ("add r1, r2, r99\n", "does not exist"),
        ("addi r1, r2, 999999\n", "does not fit"),
        ("here: nop\nhere: nop\n", "defined twice"),
        (".frobnicate 1\n", "unknown directive"),
        ('.string "\\q"\n', "unknown escape"),
    ],
)
def test_errors_are_reported_with_a_location(source, message):
    with pytest.raises(AsmError) as caught:
        assemble(source)
    assert message in str(caught.value)
    assert "<test>:" in str(caught.value)


def test_comments_and_quoting():
    memory = assemble("""
        .word ';', '#', 42   ; a comment, containing ; and , and #
    """)
    assert word_at(memory, 0) == ord(";")
    assert word_at(memory, 3) == ord("#")
    assert word_at(memory, 6) == 42


def test_image_is_little_endian_trytes():
    image = to_image(assemble(".word 1\n"))
    assert len(image) == 6
    assert int.from_bytes(image[0:2], "little", signed=True) == 1
    assert int.from_bytes(image[2:4], "little", signed=True) == 0


def test_code_cannot_be_placed_in_device_space():
    with pytest.raises(ImageError, match="negative address"):
        to_image({-1: 0})


def test_symbol_file_lists_labels_by_address():
    source = "start:  nop\n        nop\nlater:  halt\n"
    assembler = Assembler(source, "<test>")
    assembler.assemble()
    assert assembler.labels == {"start": 0, "later": 6}
    assert format_symbols(assembler.labels) == "0 start\n6 later\n"


def test_symbol_file_excludes_builtins():
    # SERIAL_DATA is a constant, not a location, so it must not appear in a
    # file a debugger uses to name addresses.
    assembler = Assembler("here: stw r1, r0, SERIAL_DATA\n", "<test>")
    assembler.assemble()
    assert "SERIAL_DATA" not in assembler.labels
    assert "here" in assembler.labels


def test_pseudo_instructions_expand():
    plain = assemble("jr ra, 0\n")
    sugar = assemble("ret\n")
    assert word_at(plain, 0) == word_at(sugar, 0)

    plain = assemble("add r5, r6, r0\n")
    sugar = assemble("mov a0, a1\n")
    assert word_at(plain, 0) == word_at(sugar, 0)


def test_abi_register_names_match_numbers():
    for name, number in isa.REGISTER_ALIASES.items():
        by_name = assemble(f"neg {name}, r0\n")
        by_number = assemble(f"neg r{number}, r0\n")
        assert word_at(by_name, 0) == word_at(by_number, 0), name


def test_space_reserves_zero_words():
    memory = assemble(".space 3\nhalt\n")
    assert word_at(memory, 0) == 0
    assert word_at(memory, 6) == 0
    assert min(k for k in memory if memory[k] != 0) >= 9


# ─── multi-file assembly and images ────────────────────────────────────────


def test_labels_are_shared_across_files():
    # What makes a guest library possible without a linker.
    assembler, memory = assemble_sources(
        [
            ("main.tasm", "_start: call helper\n        halt\n"),
            ("lib.tasm", "helper: ret\n"),
        ],
        origin=100,
    )
    assert assembler.labels["_start"] == 100
    assert assembler.labels["helper"] == 106
    assert assembler.entry() == 100


def test_entry_falls_back_to_the_origin():
    assembler, _ = assemble_sources([("a.tasm", "nop\n")], origin=500)
    assert assembler.entry() == 500


def test_a_file_can_use_a_label_defined_in_a_later_one():
    _, memory = assemble_sources(
        [("a.tasm", "li a0, target\n"), ("b.tasm", "target: halt\n")], origin=0
    )
    assert memory  # resolved in pass two, so order does not matter


def test_texe_records_the_isa_version_it_was_built_against():
    assembler, memory = assemble_sources([("a.tasm", "_start: halt\n")], origin=isa.PROGRAM_BASE)
    header = read_texe_header(to_texe(memory, assembler.entry()))
    assert header["MAGIC"] == isa.TEXE_MAGIC
    assert header["VERSION_MAJOR"] == isa.VERSION_MAJOR
    assert header["VERSION_MINOR"] == isa.VERSION_MINOR
    assert header["LOAD"] == isa.PROGRAM_BASE
    assert header["ENTRY"] == isa.PROGRAM_BASE
    assert header["LENGTH"] == isa.TRYTES_PER_WORD


def test_the_magic_spells_the_architecture_name():
    # Three 9-trit trytes, so a dump of the first six bytes reads as "T27".
    value = isa.TEXE_MAGIC
    trytes = []
    for _ in range(isa.TRYTES_PER_WORD):
        trytes.append(t.wrap(value, isa.TRITS_PER_TRYTE))
        value = (value - trytes[-1]) // 3**isa.TRITS_PER_TRYTE
    assert "".join(chr(x) for x in trytes) == isa.ARCHITECTURE


def test_timg_puts_the_header_alone_in_sector_zero():
    assembler, memory = assemble_sources([("a.tasm", "_start: halt\n")], origin=isa.PROGRAM_BASE)
    image = to_timg(to_texe(memory, assembler.entry()))
    sector_bytes = isa.SECTOR_TRYTES * 2
    assert len(image) == sector_bytes * 2, "one header sector, one payload sector"
    assert read_texe_header(image[:sector_bytes])["MAGIC"] == isa.TEXE_MAGIC


def test_org_accepts_a_spec_symbol():
    _, memory = assemble_sources([("a.tasm", ".org PROGRAM_BASE\nhalt\n")])
    assert min(memory) == isa.PROGRAM_BASE


def test_repeated_relative_branches_use_their_own_pc():
    memory = assemble("br3 a0, done, done, done\nbr3 a0, done, done, done\ndone: halt")
    field = next(f for f in isa.FORMATS["B"] if f["name"] == "off_pos")
    offsets = [t.field(word_at(memory, addr), field["lo"], field["width"])
               for addr in (0, isa.TRYTES_PER_WORD)]
    assert offsets == [1, 0]


def test_instruction_cache_expires_with_symbol_table():
    for pad in (1, 5):
        memory = assemble(f"li a0, data\nli a0, data\n.space {pad}\ndata: .word 0")
        field = next(f for f in isa.FORMATS["L"] if f["name"] == "imm")
        for address in (0, isa.TRYTES_PER_WORD):
            assert t.field(word_at(memory, address), field["lo"], field["width"]) == (
                (2 + pad) * isa.TRYTES_PER_WORD
            )
    with pytest.raises(AsmError, match="undefined symbol data"):
        assemble("li a0, data")


def test_quoted_delimiters_and_empty_operands():
    from .assembler import split_operands, strip_comment

    assert split_operands("a0, , 7, ") == ["a0", "", "7"]
    assert split_operands(" ") == []
    assert split_operands("a0, ','") == ["a0", "','"]
    assert strip_comment("   halt # a ; b") == "halt"
    assert strip_comment(' .string "x;#y" ; end') == '.string "x;#y"'
