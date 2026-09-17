"""The syntax tree.

Deliberately small. Every node carries the line it came from, so generated
assembly can emit `.line` and the debugger can put you back in the file you
actually wrote.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Node:
    line: int = 0
    # Which file this came from. Stamped after parsing rather than threaded
    # through every constructor, so that a `.line` directive can name the real
    # source even when several files are compiled as one unit.
    file: str = ""
    record_type: str = ""


# ─── expressions ───────────────────────────────────────────────────────────


@dataclass
class Number(Node):
    value: int = 0


@dataclass
class StringLit(Node):
    value: str = ""


@dataclass
class Name(Node):
    name: str = ""


@dataclass
class Unary(Node):
    op: str = ""
    operand: Node | None = None


@dataclass
class Binary(Node):
    op: str = ""
    left: Node | None = None
    right: Node | None = None


@dataclass
class Call(Node):
    callee: str = ""
    args: list = field(default_factory=list)


@dataclass
class Index(Node):
    base: Node | None = None
    offset: Node | None = None


@dataclass
class AddressOf(Node):
    target: Node | None = None


@dataclass
class Deref(Node):
    address: Node | None = None


# ─── statements ────────────────────────────────────────────────────────────


@dataclass
class Let(Node):
    name: str = ""
    value: Node | None = None
    mutable: bool = False
    size: int = 0  # zero is scalar; positive is stack array, including [1]


@dataclass
class Assign(Node):
    target: Node | None = None
    value: Node | None = None


@dataclass
class Return(Node):
    value: Node | None = None


@dataclass
class If(Node):
    condition: Node | None = None
    then: list = field(default_factory=list)
    otherwise: list = field(default_factory=list)


@dataclass
class While(Node):
    condition: Node | None = None
    body: list = field(default_factory=list)


@dataclass
class Branch(Node):
    """Three-way dispatch on the sign of a value — the one construct that
    exists because of the radix. It compiles to a single BR3."""

    value: Node | None = None
    negative: list = field(default_factory=list)
    zero: list = field(default_factory=list)
    positive: list = field(default_factory=list)


@dataclass
class Break(Node):
    pass


@dataclass
class Continue(Node):
    pass


@dataclass
class ExprStatement(Node):
    value: Node | None = None


@dataclass
class Block(Node):
    body: list = field(default_factory=list)


@dataclass
class Asm(Node):
    """Raw assembly, for the handful of things a language cannot say: reading
    a system register, touching a device, returning from a trap."""

    text: str = ""


# ─── declarations ──────────────────────────────────────────────────────────


@dataclass
class Param(Node):
    name: str = ""


@dataclass
class Func(Node):
    name: str = ""
    params: list = field(default_factory=list)
    body: list = field(default_factory=list)
    returns: bool = False


@dataclass
class Global(Node):
    name: str = ""
    size: int = 1
    initial: list = field(default_factory=list)


@dataclass
class Const(Node):
    name: str = ""
    value: int = 0


@dataclass
class Extern(Node):
    """A name defined in assembly elsewhere — the runtime, mostly."""

    name: str = ""
    is_function: bool = True


@dataclass
class Program(Node):
    declarations: list = field(default_factory=list)


@dataclass
class Record(Node):
    name: str = ""
    members: list = field(default_factory=list)
