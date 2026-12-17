"""Code generation: syntax tree to `.tasm`.

Single-accumulator with a stack. A binary operation evaluates its left side
into `a0`, pushes it, evaluates its right side into `a0`, pops the left into
`t0`, and combines. Verbose, and obviously correct — which is the right trade
for a first compiler on a machine whose own correctness was only just
established. There is no register allocator, no instruction selection beyond
one obvious choice per node, and no optimisation.

The output goes through `tas` rather than straight to an image, so everything
E2 built keeps working: the generated assembly is readable when codegen is
wrong, and `.line` directives put the debugger back in the `.t27` file.

Frame layout, per spec/abi.toml (the stack grows down):

        fp+3    saved ra
        fp+0    saved fp        <- fp
        fp-3    first local
        fp-6    second local    <- sp after the prologue
"""

from __future__ import annotations

from . import ast
from .lexer import parse_trits  # noqa: F401  (re-exported for tests)

from .builtins import BRANCH_REACH, BUILTIN_CONSTANTS

WORD = 3  # trytes


class CompileError(Exception):
    def __init__(self, where: str, message: str) -> None:
        super().__init__(f"{where}: {message}")


# Operators that map to one instruction with the operands in order.
# Operators where the two sides can be worked out in either order.
COMMUTATIVE = {"+", "*", "min", "max", "consensus", "any", "tmul"}

DIRECT = {
    "+": "add",
    "-": "sub",
    "*": "mul",
    "/": "div",
    "%": "rem",
    "<<": "shf",
    "min": "tmin",
    "max": "tmax",
    "consensus": "tcons",
    "any": "tany",
    "tmul": "tmul",
}

# Comparisons: CMP yields -1, 0 or +1, and each test keeps a different subset.
# Which BR3 arms mean "true" for this comparison.
COMPARISONS = {
    "<": ("neg",),
    "<=": ("neg", "zero"),
    ">": ("pos",),
    ">=": ("pos", "zero"),
    "==": ("zero",),
    "!=": ("neg", "pos"),
}


class Generator:
    def __init__(self, filename: str) -> None:
        self.filename = filename
        self.lines: list[str] = []
        self.data: dict[str, str] = {}
        self.consts: dict[str, int] = dict(BUILTIN_CONSTANTS)
        self.globals: dict[str, int] = {}  # name -> size in words
        self.externs: set[str] = set()
        self.functions: dict[str, int] = {}  # name -> parameter count
        self.locals: dict[str, int] = {}  # name -> frame offset
        self.mutable: set[str] = set()
        self.current: ast.Func | None = None
        self.loops: list[tuple[str, str]] = []  # (continue label, break label)
        self.next_label = 0
        self.last_line: tuple[str, int] | None = None
        self.strings: dict[str, str] = {}
        self.words: dict[int, str] = {}

    # ─── emitting ──────────────────────────────────────────────────────────

    def label(self, hint: str = "L") -> str:
        self.next_label += 1
        return f".{hint}{self.next_label}"

    def emit(self, text: str) -> None:
        self.lines.append(f"        {text}")

    def emit_label(self, name: str) -> None:
        self.lines.append(f"{name}:")

    def at(self, node: ast.Node) -> None:
        """Attribute what follows to the source line it came from."""
        where = (node.file or self.filename, node.line)
        if node.line and where != self.last_line:
            self.lines.append(f'        .line "{where[0]}", {where[1]}')
            self.last_line = where

    # Locals that live in a callee-saved register rather than a frame slot.
    # Empty outside a function.
    in_register: dict = {}

    def where(self, node: ast.Node) -> str:
        return f"{node.file or self.filename}:{node.line}"

    def push(self) -> None:
        self.emit("addi  sp, sp, -3")
        self.emit("stw   a0, sp, 0")

    def pop(self, register: str) -> None:
        self.emit(f"ldw   {register}, sp, 0")
        self.emit("addi  sp, sp, 3")

    # ─── program ───────────────────────────────────────────────────────────

    def generate(self, program: ast.Program, *, prune: bool = False) -> str:
        declared = set(self.consts)
        self.function_returns = {}
        self.discarded_call = None
        for declaration in program.declarations:
            if isinstance(declaration, ast.Record):
                continue
            if declaration.name in declared:
                raise CompileError(self.where(declaration), "duplicate declaration")
            declared.add(declaration.name)
            if isinstance(declaration, ast.Const):
                self.consts[declaration.name] = declaration.value
            elif isinstance(declaration, ast.Global):
                self.globals[declaration.name] = -declaration.size if declaration.record_type else declaration.size
            elif isinstance(declaration, ast.Extern):
                self.externs.add(declaration.name)
            elif isinstance(declaration, ast.Func):
                self.functions[declaration.name] = len(declaration.params)
                self.function_returns[declaration.name] = declaration.returns

        self.lines.append("; generated by tcomp -- edit the .t27 source instead")
        self.lines.append("")
        # A unit with a `main` is a program and gets an entry sequence. One
        # without is a library, compiled alongside assembly that supplies its
        # own `_start` — which is how the runtime can be written in the
        # language while hello.tasm stays hand-written.
        if "main" in self.functions:
            self.emit_label("_start")
            self.emit("li    sp, stack_top")
            self.emit("call  main")
            self.emit("halt")
            self.lines.append("")

        # Check every body, even if unused. Record direct calls and
        # data references while emitting code, before branch relaxation.
        self.references = {} if prune and "main" in self.functions else None
        self.inline_asm = False
        prefix = len(self.lines)
        bodies = {}
        for declaration in program.declarations:
            if isinstance(declaration, ast.Func):
                if self.references is not None:
                    self.references[declaration.name] = set()
                    self.last_line = None  # a preceding .line may disappear
                    first = len(self.lines)
                self.function(declaration)
                if self.references is not None:
                    bodies[declaration.name] = (first, len(self.lines))

        live = None
        if self.references is not None and not self.inline_asm:
            live = {"main"}
            pending = ["main"]
            while pending:
                for name in self.references[pending.pop()]:
                    if name not in live:
                        live.add(name)
                        if name in self.functions:
                            pending.append(name)
            kept = self.lines[:prefix]
            for name, (first, end) in bodies.items():
                if name in live:
                    kept.extend(self.lines[first:end])
            self.lines = kept

        self.relax_branches()

        self.lines.append("")
        self.lines.append("; --- data ---")
        self.lines.append("        .line")
        for declaration in program.declarations:
            if isinstance(declaration, ast.Global):
                if live is not None and declaration.name not in live:
                    continue
                self.emit_label(declaration.name)
                if declaration.initial:
                    values = ", ".join(str(v) for v in declaration.initial)
                    self.emit(f".word {values}")
                    padding = declaration.size - len(declaration.initial)
                    if padding > 0:
                        self.emit(f".space {padding}")
                else:
                    self.emit(f".space {declaration.size}")
        for label, directive in self.data.items():
            if live is None or label in live:
                self.emit_label(label)
                self.emit(directive)
        return "\n".join(self.lines) + "\n"

    # ─── branches that cannot reach ────────────────────────────────────────
    #
    # A three-way branch carries three offsets of six trits, so it reaches 364
    # words either way and no further. That is a great deal of code -- and a
    # long function is a real thing to write, especially in a compiler, where
    # one function decides what to do with thirty kinds of node.
    #
    # The assembler cannot fix this by itself. It could insert the jump and
    # move everything after it, but then there would be two assemblers doing
    # that identically forever (LAYOUT.md §2), and relaxation is exactly the
    # sort of thing two implementations drift on. Here there is one.
    #
    # So: where an arm cannot reach, the branch goes to a jump beside it
    # instead, and the jump goes the whole way. `jmp` takes eighteen trits and
    # reaches anywhere a program will ever be. Only the arms that need it pay
    # for it, and a program with no long function pays nothing.

    # A rewrite moves everything after it, which can put another branch out of
    # reach, so this repeats. Each round fixes at least one arm and adds three
    # words at most, so it settles; the bound is here to turn a mistake into a
    # message rather than a hang.
    RELAX_ROUNDS = 32

    def words_of(self, line: str) -> int:
        """How much room a line of the emitted assembly takes."""
        text = line.strip()
        if not text or text.endswith(":") or text.startswith(";"):
            return 0
        if text.startswith(".line"):
            return 0
        if text.startswith("."):
            # This runs over function bodies, which hold no data. Anything
            # else appearing here would be counted wrong and silently, so it
            # says so instead.
            raise CompileError("<codegen>", f"cannot measure {text}")
        return 1

    def relax_branches(self) -> None:
        if not BRANCH_REACH:  # pragma: no cover - only without spec/ tables
            return
        for _ in range(self.RELAX_ROUNDS):
            if not self.relax_round():
                return
        raise CompileError("<codegen>", "branches would not settle")

    def relax_round(self) -> bool:
        labels: dict[str, int] = {}
        index = 0
        for line in self.lines:
            if line.endswith(":") and not line.startswith(" "):
                labels[line[:-1]] = index
            else:
                index += self.words_of(line)

        out: list[str] = []
        index = 0
        changed = False
        for line in self.lines:
            text = line.strip()
            # Indented, so that a function called `br3anything` is a label and
            # not mistaken for the instruction.
            if not (line.startswith(" ") and text.startswith("br3 ")):
                out.append(line)
                index += self.words_of(line)
                continue
            register, *targets = [part.strip() for part in text[3:].split(",")]
            near, far = [], []
            stand_ins: dict[str, str] = {}
            for target in targets:
                reach = labels.get(target)
                if reach is None or abs(reach - (index + 1)) <= BRANCH_REACH:
                    near.append(target)
                    continue
                # Two arms of the same branch often go to the same place --
                # `if a == b` sends both the negative and the zero arm to the
                # same label -- and they can share one jump.
                if target not in stand_ins:
                    stand_ins[target] = self.label("far")
                    far.append((stand_ins[target], target))
                near.append(stand_ins[target])
            out.append(f"        br3   {register}, {', '.join(near)}")
            index += 1
            for stand_in, target in far:
                out.append(f"{stand_in}:")
                out.append(f"        j     {target}")
                index += 1
            changed = changed or bool(far)
        self.lines = out
        return changed

    # ─── functions ─────────────────────────────────────────────────────────

    # ─── which locals live in registers ────────────────────────────────────
    #
    # Everything used to live in the frame, so `i = i + 1` was a load, an add
    # and a store, and the loop that read it did another load every time round.
    # There are eight callee-saved registers doing nothing; the busiest few
    # locals go in them, and the rest keep their slots.
    #
    # Two rules decide eligibility. A local whose address is taken has to be
    # somewhere addressable, so it stays in the frame. And an array declared
    # with `var name[n]` is a slab in the frame, not a value -- but those are
    # globals here, so only the first rule ever fires.

    SAVED_REGISTERS = ["s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7"]

    def addressed_names(self, node, found=None):
        """Locals somebody took the address of. Those cannot leave the frame."""
        if found is None:
            found = set()
        if isinstance(node, ast.AddressOf):
            if isinstance(node.target, ast.Name):
                found.add(node.target.name)
        if isinstance(node, ast.Let) and node.size:
            found.add(node.name)
        for value in vars(node).values() if hasattr(node, "__dict__") else []:
            if isinstance(value, ast.Node):
                self.addressed_names(value, found)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, ast.Node):
                        self.addressed_names(item, found)
        return found

    def name_uses(self, node, counts=None):
        """How often each name is mentioned. A loop counter beats a name used
        once, and the registers should go to whatever is read most."""
        if counts is None:
            counts = {}
        if isinstance(node, ast.Name):
            counts[node.name] = counts.get(node.name, 0) + 1
        if isinstance(node, ast.Let):
            counts[node.name] = counts.get(node.name, 0) + 1
        if isinstance(node, ast.Assign) and isinstance(node.target, ast.Name):
            counts[node.target.name] = counts.get(node.target.name, 0) + 1
        for value in vars(node).values() if hasattr(node, "__dict__") else []:
            if isinstance(value, ast.Node):
                self.name_uses(value, counts)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, ast.Node):
                        self.name_uses(item, counts)
        return counts

    def declared_names(self, node, names=None):
        """Every parameter and `let`, in the order they are declared."""
        if names is None:
            names = []
        if isinstance(node, ast.Func):
            names.extend(p.name for p in node.params)
            for statement in node.body:
                self.declared_names(statement, names)
            return names
        if isinstance(node, ast.Let):
            names.append(node.name)
            return names
        for value in vars(node).values() if hasattr(node, "__dict__") else []:
            if isinstance(value, ast.Node):
                self.declared_names(value, names)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, ast.Node):
                        self.declared_names(item, names)
        return names

    # A register is not free: it belongs to the caller, so it is saved on the
    # way in and put back on the way out. Two instructions a call, against one
    # saved on every mention -- so a name has to be mentioned enough to pay for
    # itself, and a helper called a million times with one use of each argument
    # must not be made slower for the sake of tidiness.
    USES_TO_EARN_A_REGISTER = 4

    def plan_registers(self, node: ast.Func) -> None:
        self.in_register = {}
        addressed = self.addressed_names(node)
        counts = self.name_uses(node)
        wanted = [
            n
            for n in dict.fromkeys(self.declared_names(node))
            if n not in addressed and counts.get(n, 0) >= self.USES_TO_EARN_A_REGISTER
        ]
        wanted.sort(key=lambda n: -counts.get(n, 0))
        for name, register in zip(wanted, self.SAVED_REGISTERS):
            self.in_register[name] = register

    def function(self, node: ast.Func) -> None:
        if len(self.declared_names(node)) > 256:
            raise CompileError(self.where(node), "at most 256 local names")
        if len(node.params) > 6:
            raise CompileError(self.where(node), "at most six parameters (spec/abi.toml)")
        self.current = node
        self.locals = {}
        self.local_arrays = set()
        self.local_words = 0
        self.mutable = set()
        self.plan_registers(node)

        slots = self.count_locals(node)
        used = [r for r in self.SAVED_REGISTERS if r in self.in_register.values()]
        if slots + len(used) > 88560:
            raise CompileError(self.where(node), "local frame exceeds 88560 words")
        self.at(node)
        self.emit_label(node.name)
        self.emit("addi  sp, sp, -6")
        self.emit("stw   ra, sp, 3")
        self.emit("stw   fp, sp, 0")
        self.emit("mov   fp, sp")
        if slots or used:
            self.emit(f"addi  sp, sp, {-WORD * (slots + len(used))}")
        # A callee-saved register is the caller's, so it is put back on the way
        # out. The slots for that sit above the locals, which are counted from
        # the frame pointer downwards.
        self.saved_registers = []
        for index, register in enumerate(used):
            where = -WORD * (slots + index + 1)
            self.saved_registers.append((register, where))
            self.emit(f"stw   {register}, fp, {where}")

        # Arguments arrive in a0..a5; the ones that stay in the frame are put
        # there so that a call inside this function cannot destroy them, and
        # the ones with a register go into it for the same reason.
        for index, param in enumerate(node.params):
            offset = self.allocate(param.name, node)
            self.mutable.add(param.name)
            if param.name in self.in_register:
                self.emit(f"mov   {self.in_register[param.name]}, a{index}")
            else:
                self.emit(f"stw   a{index}, fp, {offset}")

        for statement in node.body:
            self.statement(statement)

        self.emit_label(f"{node.name}.return")
        for register, where in self.saved_registers:
            self.emit(f"ldw   {register}, fp, {where}")
        self.emit("mov   sp, fp")
        self.emit("ldw   fp, sp, 0")
        self.emit("ldw   ra, sp, 3")
        self.emit("addi  sp, sp, 6")
        self.emit("ret")
        for name, offset in self.locals.items():
            register = self.in_register.get(name)
            location = f"reg {19 + int(register[1:])}" if register else f"fp {offset}"
            self.lines.append(f";@var 1 {node.name} {name} {location}")
        self.lines.append("")
        self.current = None
        self.in_register = {}

    def count_locals(self, node) -> int:
        """Every `let` in the function, including inside nested blocks.

        Scopes do not reuse slots: a frame with one slot per declaration is
        simpler to reason about, and a function with enough locals to care is
        a function that wants splitting.
        """
        if isinstance(node, ast.Func):
            return len(node.params) + sum(self.count_locals(s) for s in node.body)
        if isinstance(node, ast.Let):
            return node.size or 1
        if isinstance(node, ast.If):
            return sum(self.count_locals(s) for s in node.then + node.otherwise)
        if isinstance(node, ast.While):
            return sum(self.count_locals(s) for s in node.body)
        if isinstance(node, ast.Block):
            return sum(self.count_locals(s) for s in node.body)
        if isinstance(node, ast.Branch):
            return sum(self.count_locals(s) for s in node.negative + node.zero + node.positive)
        return 0

    def allocate(self, name: str, node=None, size=1) -> int:
        # A second `var` of the same name in one function used to overwrite the
        # entry without growing the frame, so the *next* variable declared got
        # the same offset and the two shared a slot. It miscompiled silently.
        # There is no block scoping here, so a repeat is always a mistake.
        if name in self.locals:
            raise CompileError(
                self.where(node) if node is not None else self.filename,
                f"{name} is already a local in this function",
            )
        self.local_words += size
        offset = -WORD * self.local_words
        self.locals[name] = offset
        return offset

    # ─── statements ────────────────────────────────────────────────────────

    def statement(self, node) -> None:
        self.at(node)
        match node:
            case ast.Let():
                if node.size:
                    offset = self.allocate(node.name, node, node.size)
                    self.local_arrays.add(node.name)
                    top, end = self.label(), self.label()
                    self.emit(f"addi  t0, fp, {offset}")
                    self.emit(f"li    t1, {node.size}")
                    self.emit("li    a0, 0")
                    self.emit_label(top)
                    self.emit("stw   a0, t0, 0")
                    self.emit("addi  t0, t0, 3")
                    self.emit("addi  t1, t1, -1")
                    self.emit(f"br3   t1, {end}, {end}, {top}")
                    self.emit_label(end)
                    return
                self.expression(node.value)
                offset = self.allocate(node.name, node)
                if node.mutable:
                    self.mutable.add(node.name)
                if node.name in self.in_register:
                    self.emit(f"mov   {self.in_register[node.name]}, a0")
                else:
                    self.emit(f"stw   a0, fp, {offset}")

            case ast.Assign():
                self.assignment(node)

            case ast.Return():
                if (node.value is not None) != self.current.returns:
                    raise CompileError(self.where(node), "return does not match function result")
                if node.value is not None:
                    self.expression(node.value)
                self.emit(f"j     {self.current.name}.return")

            case ast.If():
                self.if_statement(node)

            case ast.While():
                self.while_statement(node)

            case ast.Branch():
                self.branch_statement(node)

            case ast.Break():
                if not self.loops:
                    raise CompileError(self.where(node), "break outside a loop")
                self.emit(f"j     {self.loops[-1][1]}")

            case ast.Continue():
                if not self.loops:
                    raise CompileError(self.where(node), "continue outside a loop")
                self.emit(f"j     {self.loops[-1][0]}")

            case ast.Block():
                for statement in node.body:
                    self.statement(statement)

            case ast.ExprStatement():
                self.discarded_call = node.value
                self.expression(node.value)
                self.discarded_call = None

            case ast.Asm():
                self.inline_asm = True  # arbitrary label references
                for line in node.text.splitlines():
                    if line.strip():
                        self.emit(line.strip())

            case _:
                raise CompileError(self.where(node), f"cannot generate {type(node).__name__}")

    def assignment(self, node: ast.Assign) -> None:
        target = node.target
        if isinstance(target, ast.Name):
            # A local first, and only then the globals: a local of the same
            # name shadows one, as it does everywhere else in this language.
            # Without that test, a function with a local called `digits` was
            # told it could not assign to the runtime's array of that name --
            # which the compiler on the machine had right and this one did not.
            if target.name in self.local_arrays or (target.name not in self.locals and self.globals.get(target.name, 1) != 1):
                raise CompileError(
                    self.where(node), f"{target.name} is an array; assign to an element"
                )
            # Commit the update in one instruction. This is safe only for
            # mutable register locals, never for address-taken values.
            value = node.value
            if (target.name in self.mutable and target.name in self.in_register
                    and isinstance(value, ast.Binary) and value.op in ("+", "-")):
                step = self.small_constant(value.right)
                if step:
                    self.at(value)
                    base = self.operand(value.left, "a0")
                    amount = step if value.op == "+" else -step
                    self.emit(f"addi  {self.in_register[target.name]}, {base}, {amount}")
                    return
            self.expression(node.value)
            if target.name in self.locals:
                if target.name not in self.mutable:
                    raise CompileError(
                        self.where(node),
                        f"{target.name} was declared with `let`; use `var` to reassign it",
                    )
                if target.name in self.in_register:
                    self.emit(f"mov   {self.in_register[target.name]}, a0")
                else:
                    self.emit(f"stw   a0, fp, {self.locals[target.name]}")
            elif target.name in self.globals or target.name in self.externs:
                self.load_address("t0", target.name)
                self.emit("stw   a0, t0, 0")
            else:
                raise CompileError(self.where(node), f"{target.name} is not defined")
            return

        if isinstance(target, (ast.Index, ast.Deref)):
            address = (self.index_address(target) if isinstance(target, ast.Index)
                       else self.operand(target.address, "a0"))
            if self.is_simple(node.value):
                value = self.operand(node.value, "t0")
                self.emit(f"stw   {value}, {address}, 0")
                return
            # A saved pointer survives a call on the right hand side.
            if address == "a0":
                self.push()
            self.expression(node.value)
            if address == "a0":
                self.pop("t0")
                address = "t0"
            self.emit(f"stw   a0, {address}, 0")
            return

        raise CompileError(self.where(node), "cannot assign to that")

    def index_address(self, node: ast.Index) -> str:
        """Evaluate base before index. Return a0 or a read-only saved base."""
        base = self.operand(node.base, "a0")
        fixed = self.small_constant(node.offset)
        if fixed == 0:
            return base
        if fixed is not None and abs(fixed * 3) <= 265_720:
            self.emit(f"addi  a0, {base}, {fixed * 3}")
        elif self.is_simple(node.offset):
            index = self.operand(node.offset, "t0")
            self.emit(f"shfi  t0, {index}, 1")
            self.emit(f"add   a0, {base}, t0")
        else:
            if base == "a0":
                self.push()
            self.expression(node.offset)
            self.emit("shfi  a0, a0, 1")
            if base == "a0":
                self.pop("t0")
                base = "t0"
            self.emit(f"add   a0, {base}, a0")
        return "a0"

    def if_statement(self, node: ast.If) -> None:
        otherwise = self.label("else")
        end = self.label("endif")
        self.condition(node.condition, false_label=otherwise)
        for statement in node.then:
            self.statement(statement)
        if node.otherwise:
            self.emit(f"j     {end}")
        self.emit_label(otherwise)
        for statement in node.otherwise:
            self.statement(statement)
        if node.otherwise:
            self.emit_label(end)

    def while_statement(self, node: ast.While) -> None:
        top = self.label("while")
        end = self.label("endwhile")
        self.emit_label(top)
        self.condition(node.condition, false_label=end)
        self.loops.append((top, end))
        for statement in node.body:
            self.statement(statement)
        self.loops.pop()
        self.emit(f"j     {top}")
        self.emit_label(end)

    def branch_statement(self, node: ast.Branch) -> None:
        """The one construct that exists because of the radix: one BR3, three
        destinations, no comparison and no flags."""
        self.expression(node.value)
        negative, zero, positive = self.label("neg"), self.label("zero"), self.label("pos")
        end = self.label("endbranch")
        self.emit(f"br3   a0, {negative}, {zero}, {positive}")
        for label, body in (
            (negative, node.negative),
            (zero, node.zero),
            (positive, node.positive),
        ):
            self.emit_label(label)
            for statement in body:
                self.statement(statement)
            self.emit(f"j     {end}")
        self.emit_label(end)

    # ─── conditions ────────────────────────────────────────────────────────

    def condition(self, node, false_label: str) -> None:
        """Evaluate a condition and jump to `false_label` if it is false.

        A comparison goes straight to CMP and BR3 rather than materialising a
        boolean and testing it, which is where the three-way branch earns its
        keep in ordinary code.
        """
        if isinstance(node, ast.Binary) and node.op in COMPARISONS:
            self.compare(node)
            arms = COMPARISONS[node.op]
            targets = {
                "neg": false_label,
                "zero": false_label,
                "pos": false_label,
            }
            keep = self.label("true")
            for arm in arms:
                targets[arm] = keep
            self.emit(f"br3   a0, {targets['neg']}, {targets['zero']}, {targets['pos']}")
            self.emit_label(keep)
            return

        if isinstance(node, ast.Binary) and node.op == "&&":
            self.condition(node.left, false_label)
            self.condition(node.right, false_label)
            return

        if isinstance(node, ast.Binary) and node.op == "||":
            taken = self.label("or")
            skip = self.label("orelse")
            self.condition(node.left, skip)
            self.emit(f"j     {taken}")
            self.emit_label(skip)
            self.condition(node.right, false_label)
            self.emit_label(taken)
            return

        if isinstance(node, ast.Unary) and node.op == "!":
            true_label = self.label("not")
            self.condition(node.operand, true_label)
            self.emit(f"j     {false_label}")
            self.emit_label(true_label)
            return

        # Anything else: true when non-zero.
        self.expression(node)
        keep = self.label("true")
        self.emit(f"br3   a0, {keep}, {false_label}, {keep}")
        self.emit_label(keep)

    def compare(self, node: ast.Binary) -> None:
        """Leave the comparison sign for BR3, the only consumer."""
        if self.small_constant(node.right) == 0:
            self.expression(node.left)
            return
        if self.compare_into_a0(node):
            return

        self.expression(node.left)
        self.push()
        self.expression(node.right)
        self.pop("t0")
        self.emit("cmp   a0, t0, a0")

    def compare_into_a0(self, node: ast.Binary) -> bool:
        """The same comparison without the stack, when the right side allows."""
        if not self.is_simple(node.right):
            return False
        left = self.operand(node.left, "a0")
        right = self.operand(node.right, "t0")
        self.emit(f"cmp   a0, {left}, {right}")
        return True

    # ─── expressions ───────────────────────────────────────────────────────

    def expression(self, node) -> None:
        self.at(node)
        match node:
            case ast.Number():
                self.load_constant(node.value)

            case ast.StringLit():
                self.load_address("a0", self.string_label(node.value))

            case ast.Name():
                self.name(node)

            case ast.Unary():
                self.expression(node.operand)
                if node.op == "-":
                    self.emit("neg   a0, a0")
                else:  # `!` as a value: 1 when zero, else 0
                    true_label, end = self.label("nz"), self.label("nzend")
                    self.emit(f"br3   a0, {true_label}, {true_label}, {true_label}")
                    self.emit_label(true_label)
                    self.emit("sign  a0, a0")
                    self.emit("tmul  a0, a0, a0")   # 1 if non-zero, 0 if zero
                    self.emit("li    t0, 1")
                    self.emit("sub   a0, t0, a0")
                    self.emit_label(end)

            case ast.Binary():
                self.binary(node)

            case ast.Call():
                if self.function_returns.get(node.callee) is False and node is not self.discarded_call:
                    raise CompileError(self.where(node), "void function used as a value")
                self.call(node)

            case ast.Index():
                address = self.index_address(node)
                self.emit(f"ldw   a0, {address}, 0")

            case ast.Deref():
                address = self.operand(node.address, "a0")
                self.emit(f"ldw   a0, {address}, 0")

            case ast.AddressOf():
                self.address_of(node)

            case _:
                raise CompileError(self.where(node), f"cannot evaluate {type(node).__name__}")

    # ─── operands that need no stack ───────────────────────────────────────
    #
    # The obvious way to compile `a + b` is: work out a, push it, work out b,
    # pop a, add. That is five instructions of stack traffic around one add,
    # and almost every b in this language is a variable, a constant or a
    # literal -- something that can be loaded straight into the other register
    # while a sits in a0. `raw + y * (stride + 1) * 3` was twenty instructions
    # and is now eight, and everything the machine runs is expressions like it.

    def is_simple(self, node) -> bool:
        """Whether `into` can load this without touching a0 or the stack."""
        match node:
            case ast.Number():
                return abs(node.value) <= 193_710_244
            case ast.StringLit():
                return True
            case ast.Name():
                if node.name in self.locals:
                    return True
                if node.name in self.consts:
                    return abs(self.consts[node.name]) <= 193_710_244
                if node.name in self.globals:
                    return True
                return node.name in self.externs
            case _:
                return False

    def operand(self, node, scratch: str) -> str:
        """Use an existing saved register when an instruction only reads it.

        a0 accepts any expression. t0 is for a simple second operand after
        the first has been evaluated, so it must never clobber a0.
        """
        if isinstance(node, ast.Name) and node.name in self.locals and node.name in self.in_register:
            if scratch == "a0":
                self.at(node)
            return self.in_register[node.name]
        if scratch == "a0":
            self.expression(node)
        else:
            self.into(node, scratch)
        return scratch

    def into(self, node, register: str) -> None:
        """Load a simple operand into `register`. Ask `is_simple` first."""
        match node:
            case ast.Number():
                self.emit(f"li    {register}, {node.value}")
            case ast.StringLit():
                self.load_address(register, self.string_label(node.value))
            case ast.Name():
                if node.name in self.locals and node.name in self.in_register:
                    self.emit(f"mov   {register}, {self.in_register[node.name]}")
                elif node.name in self.locals:
                    op = "addi " if node.name in self.local_arrays else "ldw  "
                    self.emit(f"{op} {register}, fp, {self.locals[node.name]}")
                elif node.name in self.consts:
                    self.emit(f"li    {register}, {self.consts[node.name]}")
                elif node.name in self.globals:
                    if self.globals[node.name] != 1:
                        self.load_address(register, node.name)
                    else:
                        self.load_address(register, node.name)
                        self.emit(f"ldw   {register}, {register}, 0")
                else:
                    self.load_address(register, node.name)
            case _:
                raise CompileError(self.where(node), "not a simple operand")

    @staticmethod
    def power_of_three(value):
        """`k` such that value == 3^k, or None. Multiplying by one is `k = 0`."""
        if value is None or value < 1:
            return None
        power = 0
        while value % 3 == 0:
            value = value // 3
            power = power + 1
        return power if value == 1 else None

    def small_constant(self, node):
        """The value, if this is a literal that fits an instruction's immediate."""
        value = None
        if isinstance(node, ast.Number):
            value = node.value
        elif (
            isinstance(node, ast.Name)
            and node.name not in self.locals
            and node.name in self.consts
        ):
            # A local of the same name shadows the constant, as it does
            # everywhere else. Without that test `a[PAD]` inside a function
            # with a local called PAD indexed by the constant instead.
            value = self.consts[node.name]
        if value is None:
            return None
        # An R-format immediate is twelve trits.
        return value if abs(value) <= 265_720 else None

    def load_constant(self, value: int) -> None:
        # LDI reaches ±193,710,244. Anything wider has to come from memory.
        if abs(value) <= 193_710_244:
            self.emit(f"li    a0, {value}")
        else:
            self.load_address("a0", self.word_label(value))
            self.emit("ldw   a0, a0, 0")

    def name(self, node: ast.Name) -> None:
        if node.name in self.locals and node.name in self.in_register:
            self.emit(f"mov   a0, {self.in_register[node.name]}")
        elif node.name in self.locals:
            op = "addi " if node.name in self.local_arrays else "ldw  "
            self.emit(f"{op} a0, fp, {self.locals[node.name]}")
        elif node.name in self.consts:
            self.load_constant(self.consts[node.name])
        elif node.name in self.globals:
            if self.globals[node.name] != 1:
                # An array names its address, not its first element. A scalar
                # names its value. The same rule C settled on, for the same
                # reason: an array is never worth copying by accident.
                self.load_address("a0", node.name)
            else:
                self.load_address("t0", node.name)
                self.emit("ldw   a0, t0, 0")
        elif node.name in self.externs:
            self.load_address("a0", node.name)
        else:
            raise CompileError(self.where(node), f"{node.name} is not defined")

    def address_of(self, node: ast.AddressOf) -> None:
        target = node.target
        if isinstance(target, ast.Name):
            if target.name in self.locals:
                self.emit(f"addi  a0, fp, {self.locals[target.name]}")
            elif target.name in self.globals or target.name in self.externs:
                self.load_address("a0", target.name)
            else:
                raise CompileError(self.where(node), f"{target.name} is not defined")
            return
        if isinstance(target, ast.Index):
            self.expression(target.base)
            self.push()
            self.expression(target.offset)
            self.emit("li    t1, 3")
            self.emit("mul   a0, a0, t1")
            self.pop("t0")
            self.emit("add   a0, t0, a0")
            return
        raise CompileError(self.where(node), "cannot take the address of that")

    def binary(self, node: ast.Binary) -> None:
        if node.op in COMPARISONS:
            # As a value rather than a condition: 1 or 0.
            self.compare(node)
            arms = COMPARISONS[node.op]
            one, zero, end = self.label("t"), self.label("f"), self.label("cmpend")
            targets = {"neg": zero, "zero": zero, "pos": zero}
            for arm in arms:
                targets[arm] = one
            self.emit(f"br3   a0, {targets['neg']}, {targets['zero']}, {targets['pos']}")
            self.emit_label(one)
            self.emit("li    a0, 1")
            self.emit(f"j     {end}")
            self.emit_label(zero)
            self.emit("li    a0, 0")
            self.emit_label(end)
            return

        if node.op in ("&&", "||"):
            false_label, end = self.label("f"), self.label("bend")
            self.condition(node, false_label)
            self.emit("li    a0, 1")
            self.emit(f"j     {end}")
            self.emit_label(false_label)
            self.emit("li    a0, 0")
            self.emit_label(end)
            return

        if node.op == ">>":
            # One shift instruction; the sign of the amount picks the
            # direction, so a right shift is a left shift by a negated amount.
            if self.is_simple(node.right):
                self.expression(node.left)
                self.into(node.right, "t0")
                self.emit("neg   t0, t0")
                self.emit("shf   a0, a0, t0")
                return
            self.expression(node.left)
            self.push()
            self.expression(node.right)
            self.emit("neg   a0, a0")
            self.pop("t0")
            self.emit("shf   a0, t0, a0")
            return

        instruction = DIRECT.get(node.op)
        if instruction is None:
            raise CompileError(self.where(node), f"unknown operator {node.op}")

        # Multiplying by a power of three is a shift, which is what a shift
        # *is* on this machine. `a[i]` is `a + i * 3`, so this is every array
        # access there has ever been.
        power = self.power_of_three(self.small_constant(node.right))
        if power is not None and node.op == "*":
            if power:
                left = self.operand(node.left, "a0")
                self.emit(f"shfi  a0, {left}, {power}")
            else:
                self.expression(node.left)
            return

        # Adding or subtracting a literal is one instruction with the number
        # inside it. Addressing is made of these: `x + 3`, `at - 1`, `p + PAD`.
        small = self.small_constant(node.right)
        if small is not None and node.op in ("+", "-"):
            if small:
                left = self.operand(node.left, "a0")
                self.emit(f"addi  a0, {left}, {small if node.op == '+' else -small}")
            else:
                self.expression(node.left)
            return

        if self.is_simple(node.right):
            left = self.operand(node.left, "a0")
            right = self.operand(node.right, "t0")
            self.emit(f"{instruction:<5} a0, {left}, {right}")
            return

        # The other way round, when the operator does not mind which side is
        # which. `y * (stride + 1)` is this: the complicated half goes in a0
        # and the simple half joins it.
        if node.op in COMMUTATIVE and self.is_simple(node.left):
            self.expression(node.right)
            left = self.operand(node.left, "t0")
            self.emit(f"{instruction:<5} a0, {left}, a0")
            return

        self.expression(node.left)
        self.push()
        self.expression(node.right)
        self.pop("t0")
        self.emit(f"{instruction:<5} a0, t0, a0")

    def constant_operand(self, node, what: str) -> int:
        """An argument that has to be known at compile time."""
        if isinstance(node, ast.Number):
            return node.value
        if isinstance(node, ast.Name) and node.name in self.consts:
            return self.consts[node.name]
        raise CompileError(self.where(node), f"{what} must be a constant")

    def intrinsic(self, node: ast.Call) -> bool:
        """System register access, which no sequence of ordinary expressions
        can express. Two calls rather than an `asm` escape, so the kernel is
        written in the language all the way down."""
        if node.callee == "sysread":
            if len(node.args) != 1:
                raise CompileError(self.where(node), "sysread takes a register number")
            number = self.constant_operand(node.args[0], "a system register number")
            self.emit(f"rdsys a0, {number}")
            return True

        if node.callee == "syscall":
            # TRAP takes its number as an immediate, so it cannot be computed.
            # Arguments go through the stack for the same reason ordinary calls
            # do: evaluating a later one could destroy an earlier one.
            if not node.args:
                raise CompileError(self.where(node), "syscall takes a number")
            number = self.constant_operand(node.args[0], "a system call number")
            arguments = node.args[1:]
            if len(arguments) > 6:
                raise CompileError(self.where(node), "at most six arguments (spec/abi.toml)")
            # Keep syscall argument order, including reads before a call.
            # Only the prefix before the last complex value needs saving.
            last = len(arguments) - 1
            while last >= 0 and self.is_simple(arguments[last]):
                last -= 1
            for index, argument in enumerate(arguments):
                if index > last:
                    self.at(argument)
                    self.into(argument, f"a{index}")
                else:
                    self.expression(argument)
                    if index < last:
                        self.push()
                    elif index:
                        self.emit(f"mov   a{index}, a0")
            for index in reversed(range(last)):
                self.pop(f"a{index}")
            self.emit(f"trap  {number}")
            return True

        if node.callee == "syswrite":
            if len(node.args) != 2:
                raise CompileError(self.where(node), "syswrite takes a register number and a value")
            number = self.constant_operand(node.args[0], "a system register number")
            self.expression(node.args[1])
            self.emit(f"wrsys a0, {number}")
            return True

        return False

    def call(self, node: ast.Call) -> None:
        if self.intrinsic(node):
            return
        if node.callee not in self.functions and node.callee not in self.externs:
            raise CompileError(self.where(node), f"{node.callee} is not defined")
        expected = self.functions.get(node.callee)
        if expected is not None and len(node.args) != expected:
            raise CompileError(
                self.where(node),
                f"{node.callee} takes {expected} argument(s), got {len(node.args)}",
            )
        if len(node.args) > 6:
            raise CompileError(self.where(node), "at most six arguments (spec/abi.toml)")

        # Evaluate onto the stack, then load the registers: an argument cannot
        # go straight into a0..a5 because working out a later one might call
        # something and destroy it. That is only true of arguments that take
        # work, though -- a variable, a constant or a literal can be loaded
        # last, into its own register, and most arguments are one of those.
        involved = [(i, a) for i, a in enumerate(node.args) if not self.is_simple(a)]
        # Nothing can clobber the last result once moved to its final
        # register. Restore earlier arguments only after that move.
        for index, arg in involved:
            self.expression(arg)
            if index != involved[-1][0]:
                self.push()
            elif index:
                self.emit(f"mov   a{index}, a0")
        for index, _ in reversed(involved[:-1]):
            self.pop(f"a{index}")
        for index, arg in enumerate(node.args):
            if self.is_simple(arg):
                self.into(arg, f"a{index}")
        if self.references is not None and node.callee in self.functions:
            self.references[self.current.name].add(node.callee)
        self.emit(f"call  {node.callee}")

    # ─── literal pools ─────────────────────────────────────────────────────

    def load_address(self, register: str, label: str) -> None:
        if self.references is not None:
            self.references[self.current.name].add(label)
        self.emit(f"li    {register}, {label}")

    def string_label(self, text: str) -> str:
        if text not in self.strings:
            name = f".str{len(self.strings)}"
            self.strings[text] = name
            escaped = (
                text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
            )
            self.data[name] = f'.string "{escaped}"'
        return self.strings[text]

    def word_label(self, value: int) -> str:
        """A constant too wide for an instruction, in memory.

        Numbered in the order they are met, as the strings are. It used to be
        numbered by the value's hash, which was shorter to write and gave two
        different constants the same label whenever their last six digits
        agreed -- and the second one would then quietly load the first.
        """
        if value not in self.words:
            self.words[value] = f".word{len(self.words)}"
            self.data[self.words[value]] = f".word {value}"
        return self.words[value]


def compile_sources(sources: list[tuple[str, str]], *, prune: bool = False) -> str:
    """Compile several files as one unit, the way tas assembles several.

    Names are visible across all of them, so a program and the runtime it uses
    need no forward declarations of each other. Use prune only for a program
    entered at main with no external references to its code or data.
    """
    from .parser import _parse_for_codegen
    from .builtins import BUILTIN_CONSTANTS as builtin

    declarations = []
    # One table of constants for the whole unit, so a `const` in one file can
    # be an array's size in another. The parser needs them while it parses,
    # which is why they are threaded through rather than collected afterwards.
    constants = dict(builtin)
    records, bindings = {}, {}
    for filename, text in sources:
        tree = _parse_for_codegen(text, filename, constants, records, bindings)
        declarations.extend(tree.declarations)
    label = sources[0][0] if sources else "<input>"
    return Generator(label).generate(ast.Program(declarations=declarations), prune=prune)


def compile_source(source: str, filename: str) -> str:
    return compile_sources([(filename, source)])
