"""tas — the T27 assembler.

Two passes: the first fixes addresses and labels, the second encodes. Encoding
tables come from spec/ via generated/isa.py, and nothing here imports from hw/.

Syntax:

    ; comment                        (also # )
    label:                           on its own line or before an instruction
            ldi   r1, message
            br3   r2, neg, zero, pos
            .org  0
            .word 42, 0t+--, 'A'
            .string "Hello\\n"        one word per character, zero-terminated
            .space 16                 that many zero words

Registers may be named r0..r26 or by their ABI role — ra, sp, fp, gp, a0..a5,
t0..t7, s0..s7 — from spec/abi.toml. Device addresses, system register numbers
and trap causes are predefined symbols from spec/, so guest code never spells
out an MMIO address or a cause code (CLAUDE.md, zone separation).

A few pseudo-instructions expand to real ones; see PSEUDO below.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field as dc_field
from pathlib import Path

from . import ternary as t
from .generated import isa

WORD_TRYTES = isa.TRYTES_PER_WORD
TRYTE_RADIX = 3 ** isa.TRITS_PER_TRYTE
TRYTE_BIAS = TRYTE_RADIX // 2

REGISTER = re.compile(r"^r(\d+)$", re.IGNORECASE)
LABEL_DEF = re.compile(r"^([A-Za-z_.][\w.]*):$")
IDENTIFIER = re.compile(r"^[A-Za-z_.][\w.]*$")

ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\", '"': '"', "'": "'"}

# Device addresses, system register numbers and cause codes, from spec/.
BUILTIN_SYMBOLS = dict(isa.BUILTIN_SYMBOLS)

# Sugar. Each entry is (real mnemonic, arity, rewrite).
PSEUDO = {
    "RET":  ("JR",  0, lambda ops: ["ra", "0"]),
    "CALL": ("JAL", 1, lambda ops: ["ra", ops[0]]),
    "J":    ("JMP", 1, lambda ops: ops),
    "LI":   ("LDI", 2, lambda ops: ops),
    "MOV":  ("ADD", 2, lambda ops: [ops[0], ops[1], "r0"]),
    # Negation *is* tritwise inversion in balanced ternary, so NOT and NEG are
    # one instruction under two names.
    "NOT":  ("NEG", 2, lambda ops: ops),
}


class AsmError(Exception):
    def __init__(self, where: str, message: str) -> None:
        super().__init__(f"{where}: {message}")


@dataclass
class Item:
    """One assembled thing: an instruction or a run of data words."""

    where: str
    address: int
    trytes: int
    mnemonic: str | None = None
    operands: list[str] = dc_field(default_factory=list)
    data: list[str] = dc_field(default_factory=list)


# ─── lexing ────────────────────────────────────────────────────────────────


def split_operands(text: str) -> list[str]:
    """Split on commas, but not inside a string or character literal."""
    if '"' not in text and "'" not in text:
        parts = text.split(",")
        if not parts[-1].strip():
            parts.pop()
        return [part.strip() for part in parts]
    out, current, quote = [], "", None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            current += c
            if c == "\\" and i + 1 < len(text):
                current += text[i + 1]
                i += 1
            elif c == quote:
                quote = None
        elif c in "\"'":
            quote, current = c, current + c
        elif c == ",":
            out.append(current.strip())
            current = ""
        else:
            current += c
        i += 1
    if current.strip():
        out.append(current.strip())
    return out


def strip_comment(line: str) -> str:
    if '"' not in line and "'" not in line:
        return line.partition(";")[0].partition("#")[0].strip()
    out, quote = "", None
    i = 0
    while i < len(line):
        c = line[i]
        if quote:
            out += c
            if c == "\\" and i + 1 < len(line):
                out += line[i + 1]
                i += 1
            elif c == quote:
                quote = None
        elif c in "\"'":
            quote, out = c, out + c
        elif c in ";#":
            break
        else:
            out += c
        i += 1
    return out.strip()


def unquote(text: str, where: str) -> str:
    if len(text) < 2 or text[0] != text[-1] or text[0] not in "\"'":
        raise AsmError(where, f"expected a quoted literal, got {text}")
    body, out, i = text[1:-1], "", 0
    while i < len(body):
        if body[i] == "\\" and i + 1 < len(body):
            escape = body[i + 1]
            if escape not in ESCAPES:
                raise AsmError(where, f"unknown escape \\{escape}")
            out += ESCAPES[escape]
            i += 2
        else:
            out += body[i]
            i += 1
    return out


# ─── passes ────────────────────────────────────────────────────────────────


def _encoding(definition):
    """Resolve invariant field positions and bounds once per ISA instruction."""
    fields = {f["name"]: f for f in isa.FORMATS[definition["format"]]}
    opcode = definition["opcode"] * t.POW3[fields["opcode"]["lo"]]
    operands = tuple((fields[name], t.max_magnitude(fields[name]["width"]), t.POW3[fields[name]["lo"]])
                     for name in definition["operands"])
    return opcode, operands


_ENCODINGS = {name: _encoding(definition) for name, definition in isa.INSNS.items()}
_RELATIVE = {name for name, (_, operands) in _ENCODINGS.items()
             if any(field["kind"] == "reloff" for field, _, _ in operands)}


class Assembler:
    """Files are laid out in the order they are added, sharing one address
    counter and one symbol table, so a label defined in any of them is visible
    to all. That is what makes a guest library possible without a linker."""

    def __init__(self, source: str = "", name: str = "<input>", origin: int = 0) -> None:
        self.symbols: dict[str, int] = dict(BUILTIN_SYMBOLS)
        # Labels only — the builtins are constants, not addresses, so they do
        # not belong in a symbol file a debugger will use to name locations.
        self.labels: dict[str, int] = {}
        self.items: list[Item] = []
        self.origin = origin
        self.address = origin
        # Set by `.line`, so code generated from another language reports the
        # file it was actually written in rather than the assembly in between.
        self.source_override: str | None = None
        self._pending: list[tuple[str, str]] = [(name, source)] if source else []

    def add(self, name: str, text: str) -> None:
        self._layout(name, text)

    def finish(self) -> dict[int, int]:
        return self._emit()

    def assemble(self) -> dict[int, int]:
        for name, text in self._pending:
            self._layout(name, text)
        self._pending = []
        return self.finish()

    def entry(self) -> int:
        """Where execution starts: `_start` if it exists, else the origin."""
        return self.labels.get("_start", self.origin)

    # pass 1 — addresses and labels

    def _layout(self, name: str, text: str) -> None:
        address = self.address
        self.source_override = None
        for number, raw in enumerate(text.splitlines(), start=1):
            where = self.source_override or f"{name}:{number}"
            line = strip_comment(raw)
            if not line:
                continue

            while (match := LABEL_DEF.match(line.split()[0])) is not None:
                label = match.group(1)
                if label in self.symbols:
                    raise AsmError(where, f"{label} defined twice")
                self.symbols[label] = address
                self.labels[label] = address
                line = line[len(match.group(0)) :].strip()
                if not line:
                    break
            if not line:
                continue

            head, _, tail = line.partition(" ")
            head = head.strip()
            operands = split_operands(tail)

            if head.startswith("."):
                address = self._layout_directive(where, head, operands, address)
            else:
                if (pseudo := PSEUDO.get(head.upper())) is not None:
                    real, arity, rewrite = pseudo
                    if len(operands) != arity:
                        raise AsmError(
                            where,
                            f"{head.lower()} takes {arity} operand(s), got {len(operands)}",
                        )
                    head, operands = real, rewrite(operands)
                if isa.INSNS.get(head.upper()) is None:
                    raise AsmError(where, f"unknown instruction {head}")
                self.items.append(
                    Item(where, address, WORD_TRYTES, mnemonic=head.upper(), operands=operands)
                )
                address += WORD_TRYTES
        self.address = address

    def _const(self, where: str, text: str) -> int:
        """A value that must be known during layout: a literal, or a symbol
        from spec/. Not a forward label, whose address is not fixed yet."""
        literal = self._literal(where, text, soft=True)
        if literal is not None:
            return literal
        if text in self.symbols:
            return self.symbols[text]
        raise AsmError(where, f"{text} is not a constant known at this point")

    def _layout_directive(self, where: str, name: str, operands: list[str], address: int) -> int:
        if name == ".org":
            if len(operands) != 1:
                raise AsmError(where, ".org takes one address")
            return self._const(where, operands[0])

        if name == ".word":
            if not operands:
                raise AsmError(where, ".word needs at least one value")
            self.items.append(
                Item(where, address, WORD_TRYTES * len(operands), data=operands)
            )
            return address + WORD_TRYTES * len(operands)

        if name == ".line":
            # `.line "path/to/file.t27", 42`, or bare `.line` to go back to
            # attributing code to the assembly file itself.
            if not operands:
                self.source_override = None
                return address
            if len(operands) != 2:
                raise AsmError(where, '.line takes a quoted file and a line, comma separated')
            file = unquote(operands[0], where)
            self.source_override = f"{file}:{self._const(where, operands[1])}"
            return address

        if name == ".space":
            if len(operands) != 1:
                raise AsmError(where, ".space takes a word count")
            words = self._const(where, operands[0])
            if words < 0:
                raise AsmError(where, ".space needs a non-negative count")
            self.items.append(Item(where, address, WORD_TRYTES * words))
            return address + WORD_TRYTES * words

        if name == ".string":
            if len(operands) != 1:
                raise AsmError(where, ".string takes one quoted string")
            text = unquote(operands[0], where)
            # One word per character, zero-terminated. PROJECT.md §2: no UTF-8,
            # no surrogates, no variable-length anything.
            words = [str(ord(c)) for c in text] + ["0"]
            self.items.append(Item(where, address, WORD_TRYTES * len(words), data=words))
            return address + WORD_TRYTES * len(words)

        raise AsmError(where, f"unknown directive {name}")

    # pass 2 — encode

    def _emit(self) -> dict[int, int]:
        memory: dict[int, int] = {}
        # All labels are fixed for this pass. Only relative operands depend
        # on the instruction's own address. Never share values across images.
        encoded = {}
        for item in self.items:
            if item.mnemonic is not None:
                if item.mnemonic in _RELATIVE:
                    word = self._encode(item)
                else:
                    key = (item.mnemonic, *item.operands)
                    word = encoded.get(key)
                    if word is None:
                        word = self._encode(item)
                        if len(encoded) < 4096:
                            encoded[key] = word
                self._write_word(memory, item.address, word)
            elif not item.data:
                # .space must also clear earlier data when .org moves back.
                for address in range(item.address, item.address + item.trytes):
                    memory[address] = 0
            else:
                for i, expression in enumerate(item.data):
                    value = self._value(item.where, expression)
                    self._write_word(memory, item.address + i * WORD_TRYTES, value)
        return memory

    def _write_word(self, memory: dict[int, int], address: int, value: int) -> None:
        # Bias before divmod so each remainder falls in the balanced
        # tryte range. Dropping the last carry wraps to the word width.
        for i in range(WORD_TRYTES):
            value, digit = divmod(value + TRYTE_BIAS, TRYTE_RADIX)
            memory[address + i] = digit - TRYTE_BIAS

    def _encode(self, item: Item) -> int:
        word, operands = _ENCODINGS[item.mnemonic]
        if len(item.operands) != len(operands):
            expected = isa.INSNS[item.mnemonic]["operands"]
            raise AsmError(
                item.where,
                f"{item.mnemonic.lower()} takes {len(expected)} operand(s) "
                f"({', '.join(expected) or 'none'}), got {len(item.operands)}",
            )

        for (field, limit, place), text in zip(operands, item.operands):
            value = self._operand(item, field, text)
            if abs(value) > limit:
                raise AsmError(
                    item.where,
                    f"{field['name']} = {value} does not fit in {field['width']} trits (±{limit})",
                )
            word += value * place
        return word

    def _operand(self, item: Item, f: dict, text: str) -> int:
        if f["kind"] == "reg":
            if (alias := isa.REGISTER_ALIASES.get(text.lower())) is not None:
                return alias - isa.REGISTER_BIAS
            match = REGISTER.match(text)
            if not match:
                raise AsmError(item.where, f"expected a register, got {text}")
            n = int(match.group(1))
            if not 0 <= n < isa.REGISTERS:
                raise AsmError(item.where, f"r{n} does not exist (r0..r{isa.REGISTERS - 1})")
            return n - isa.REGISTER_BIAS

        if f["kind"] == "reloff":
            target = self._value(item.where, text)
            following = item.address + WORD_TRYTES
            distance = target - following
            if distance % WORD_TRYTES:
                raise AsmError(
                    item.where, f"branch target {text} is not on a word boundary"
                )
            return distance // WORD_TRYTES

        return self._value(item.where, text)

    def _value(self, where: str, text: str) -> int:
        literal = self._literal(where, text, soft=True)
        if literal is not None:
            return literal
        if text in self.symbols:
            return self.symbols[text]
        if IDENTIFIER.match(text):
            raise AsmError(where, f"undefined symbol {text}")
        raise AsmError(where, f"cannot parse {text}")

    def _literal(self, where: str, text: str, soft: bool = False):
        trits = t.parse_trits(text) if text.startswith("0t") else None
        if trits is not None:
            return trits
        if text.startswith("'"):
            character = unquote(text, where)
            if len(character) != 1:
                raise AsmError(where, f"{text} is not a single character")
            return ord(character)
        try:
            return int(text, 0)
        except ValueError:
            if soft:
                return None
            raise AsmError(where, f"expected a number, got {text}") from None


# ─── entry points ──────────────────────────────────────────────────────────


def assemble_sources(sources: list[tuple[str, str]], origin: int = 0) -> tuple[Assembler, dict]:
    """Assemble several files as one unit, with labels shared across them.

    Not a linker: no relocations, no separate compilation. That is deliberate
    (spec/formats.toml, `[tobj]`) — this is the smallest thing that lets a
    guest library exist, and E3's compiler can say what a real object format
    needs once it knows.
    """
    assembler = Assembler(origin=origin)
    for name, text in sources:
        assembler.add(name, text)
    return assembler, assembler.finish()


def assemble_files(paths: list[Path], origin: int = 0) -> tuple[Assembler, dict]:
    return assemble_sources(
        [(path.as_posix(), path.read_text(encoding="utf-8")) for path in paths], origin
    )


def format_symbols(labels: dict[str, int]) -> str:
    """A symbol file: one `address name` per line, lowest first.

    Enough for a trace to say `putnum+6` instead of `93`, which is the whole
    difference between a trace a human reads and one they scroll past.
    """
    lines = [f"{address} {name}" for name, address in sorted(labels.items(), key=lambda kv: kv[1])]
    return "\n".join(lines) + "\n"


def format_lines(assembler: "Assembler") -> str:
    """A line table: one `address file:line` per instruction, lowest first.

    What lets a debugger break on a source line rather than only on a label,
    which is the difference between debugging the program you wrote and the
    program as laid out.
    """
    rows = sorted(
        (item.address, item.where) for item in assembler.items if item.mnemonic is not None
    )
    return "\n".join(f"{address} {where}" for address, where in rows) + "\n"
