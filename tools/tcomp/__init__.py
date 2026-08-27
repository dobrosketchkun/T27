"""tcomp — the T27 language compiler.

Emits `.tasm`, which tas assembles. That keeps the generated code readable
when codegen is wrong, and lets `.line` directives put the debugger back in
the `.t27` source. See docs/LANGUAGE.md.
"""

from .codegen import CompileError, Generator, compile_source, compile_sources
from .lexer import LexError, tokenize
from .parser import ParseError, parse

__all__ = [
    "CompileError",
    "Generator",
    "LexError",
    "ParseError",
    "compile_source",
    "compile_sources",
    "parse",
    "tokenize",
]
