"""Tokens for the T27 language.

Nothing exotic. Literals accept the same three forms the assembler does —
decimal, `0t` trit notation, and character constants — because a program that
has to write out a trit pattern should be able to write it the way the machine
prints it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

KEYWORDS = {
    "func",
    "return",
    "let",
    "var",
    "const",
    "if",
    "else",
    "while",
    "break",
    "continue",
    "branch",
    "neg",
    "zero",
    "pos",
    "word",
    "asm",
    "extern",
    "record",
    "sizeof",
    "module",
}

# Longest first, so `<<` is not read as two `<`.
OPERATORS = [
    "<<",
    ">>",
    "<=",
    ">=",
    "==",
    "!=",
    "->",
    "&&",
    "||",
    "+",
    "-",
    "*",
    "/",
    "%",
    "<",
    ">",
    "=",
    "!",
    "&",
    "(",
    ")",
    "{",
    "}",
    "[",
    "]",
    ",",
    ";",
    ":",
    "@",
    ".",
]

# Tritwise operators are words rather than symbols: there is no traditional
# spelling to borrow, and invented punctuation would read worse than the name.
WORD_OPERATORS = {"min", "max", "consensus", "any", "tmul"}

IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
NUMBER = re.compile(r"0t[+0-]+|-?\d+")
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\", '"': '"', "'": "'"}


class LexError(Exception):
    def __init__(self, where: str, message: str) -> None:
        super().__init__(f"{where}: {message}")


@dataclass
class Token:
    kind: str  # "name" | "keyword" | "op" | "number" | "string" | "eof"
    text: str
    value: int | str | None
    line: int
    column: int

    def __repr__(self) -> str:  # keeps parser errors readable
        return f"{self.kind}({self.text!r})"


def parse_trits(text: str) -> int:
    value = 0
    for c in text[2:]:
        value = value * 3 + {"+": 1, "0": 0, "-": -1}[c]
    return value


def unescape(body: str, where: str) -> str:
    out, i = "", 0
    while i < len(body):
        if body[i] == "\\" and i + 1 < len(body):
            escape = body[i + 1]
            if escape not in ESCAPES:
                raise LexError(where, f"unknown escape \\{escape}")
            out += ESCAPES[escape]
            i += 2
        else:
            out += body[i]
            i += 1
    return out


def tokenize(source: str, filename: str = "<input>") -> list[Token]:
    tokens: list[Token] = []
    line, start_of_line, i = 1, 0, 0
    n = len(source)

    def where() -> str:
        return f"{filename}:{line}"

    while i < n:
        c = source[i]

        if c == "\n":
            line += 1
            i += 1
            start_of_line = i
            continue
        if c in " \t\r":
            i += 1
            continue
        if source.startswith("//", i):
            while i < n and source[i] != "\n":
                i += 1
            continue

        column = i - start_of_line + 1

        if c == '"':
            j = i + 1
            while j < n and source[j] != '"':
                j += 2 if source[j] == "\\" else 1
            if j >= n:
                raise LexError(where(), "unterminated string")
            tokens.append(
                Token("string", source[i : j + 1], unescape(source[i + 1 : j], where()), line, column)
            )
            i = j + 1
            continue

        if c == "'":
            j = i + 1
            while j < n and source[j] != "'":
                j += 2 if source[j] == "\\" else 1
            if j >= n:
                raise LexError(where(), "unterminated character literal")
            text = unescape(source[i + 1 : j], where())
            if len(text) != 1:
                raise LexError(where(), f"{source[i : j + 1]} is not a single character")
            tokens.append(Token("number", source[i : j + 1], ord(text), line, column))
            i = j + 1
            continue

        if (match := IDENTIFIER.match(source, i)) is not None:
            text = match.group(0)
            if text in KEYWORDS:
                kind = "keyword"
            elif text in WORD_OPERATORS:
                kind = "op"
            else:
                kind = "name"
            tokens.append(Token(kind, text, None, line, column))
            i = match.end()
            continue

        # A leading `-` is a number only where a value cannot already have
        # ended; otherwise it is subtraction.
        can_be_sign = not tokens or (
            tokens[-1].kind == "op" and tokens[-1].text not in (")", "]")
        )
        if (match := NUMBER.match(source, i)) is not None and (
            not match.group(0).startswith("-") or can_be_sign
        ):
            text = match.group(0)
            value = parse_trits(text) if text.startswith("0t") else int(text)
            tokens.append(Token("number", text, value, line, column))
            i = match.end()
            continue

        for op in OPERATORS:
            if source.startswith(op, i):
                tokens.append(Token("op", op, None, line, column))
                i += len(op)
                break
        else:
            raise LexError(where(), f"unexpected character {c!r}")

    tokens.append(Token("eof", "", None, line, 1))
    return tokens
