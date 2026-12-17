"""Recursive descent, with precedence climbing for expressions."""

from __future__ import annotations

from collections import OrderedDict
from threading import Lock

from . import ast
from .builtins import BUILTIN_CONSTANTS
from .lexer import Token, tokenize

# Loosest first. Comparisons do not chain.
PRECEDENCE = [
    ["||"],
    ["&&"],
    ["==", "!=", "<", "<=", ">", ">="],
    ["min", "max", "consensus", "any", "tmul"],
    ["+", "-"],
    ["*", "/", "%"],
    ["<<", ">>"],
]


class ParseError(Exception):
    def __init__(self, where: str, message: str) -> None:
        super().__init__(f"{where}: {message}")


class Parser:
    def __init__(
        self, source: str, filename: str = "<input>", constants: dict | None = None,
        records=None, bindings=None,
    ) -> None:
        self.filename = filename
        self.tokens: list[Token] = tokenize(source, filename)
        self.at = 0
        self.namespace = ""
        self.records = {} if records is None else records
        self.bindings = {} if bindings is None else bindings
        self.local_types = {}
        # Named constants usable in array sizes, which must be known during
        # parsing. Declared-before-use, which is all a size needs -- and
        # shared across the files of a unit, because everything else in the
        # language is. A `const` in the first file and an array of that size
        # in the third is the ordinary way to write a program here, and it
        # used to be a parse error with nothing to say why.
        self.constants: dict[str, int] = (
            BUILTIN_CONSTANTS.copy() if constants is None else constants
        )

    # ─── token handling ────────────────────────────────────────────────────

    @property
    def token(self) -> Token:
        return self.tokens[self.at]

    def where(self, token: Token | None = None) -> str:
        return f"{self.filename}:{(token or self.token).line}"

    def advance(self) -> Token:
        token = self.tokens[self.at]
        if token.kind != "eof":
            self.at += 1
        return token

    def looking_at(self, *texts: str) -> bool:
        return self.token.text in texts and self.token.kind in ("op", "keyword")

    def accept(self, *texts: str) -> Token | None:
        return self.advance() if self.looking_at(*texts) else None

    def expect(self, *texts: str) -> Token:
        if not self.looking_at(*texts):
            wanted = " or ".join(texts)
            raise ParseError(self.where(), f"expected {wanted}, found {self.token.text or 'end'}")
        return self.advance()

    def expect_name(self) -> Token:
        if self.token.kind != "name":
            raise ParseError(self.where(), f"expected a name, found {self.token.text or 'end'}")
        token = self.advance()
        name = token.text
        while self.looking_at(":") and self.tokens[self.at + 1].text == ":":
            self.advance()
            self.advance()
            if self.token.kind != "name":
                raise ParseError(self.where(), "expected a qualified name")
            name += "." + self.advance().text
        return Token(token.kind, name, token.value, token.line, token.column)

    def declaration_name(self):
        name = self.expect_name().text
        if "." in name:
            raise ParseError(self.where(), "declarations require an unqualified name")
        return self.namespace + name

    # ─── program ───────────────────────────────────────────────────────────

    def parse(self) -> ast.Program:
        declarations = []
        if self.accept("module"):
            self.namespace = self.expect_name().text + "."
            self.accept(";")
        while self.token.kind != "eof":
            declarations.append(self.declaration())
        return ast.Program(declarations=declarations)

    def declaration(self):
        if self.looking_at("record"):
            line = self.advance().line
            name = self.declaration_name()
            if name in self.records:
                raise ParseError(self.where(), "duplicate record")
            self.expect("{")
            members = []
            while not self.looking_at("}"):
                member = self.expect_name().text
                if member in members:
                    raise ParseError(self.where(), "duplicate record field")
                members.append(member)
                if not self.accept(","):
                    break
            self.expect("}")
            if not members:
                raise ParseError(self.where(), "record must have fields")
            self.records[name] = members
            return ast.Record(name=name, members=members, line=line)
        if self.looking_at("func"):
            return self.function()
        if self.looking_at("var"):
            return self.global_variable()
        if self.looking_at("const"):
            return self.constant()
        if self.looking_at("extern"):
            return self.extern()
        raise ParseError(self.where(), f"expected a declaration, found {self.token.text or 'end'}")

    def function(self) -> ast.Func:
        self.local_types = {}
        line = self.expect("func").line
        name = self.declaration_name()
        self.expect("(")
        params = []
        while not self.looking_at(")"):
            param = self.expect_name()
            self.local_types[param.text] = self.type_annotation()
            params.append(ast.Param(name=param.text, line=param.line))
            if not self.accept(","):
                break
        self.expect(")")
        returns = self.accept("->") is not None
        if returns:
            self.expect("word")
        body = self.block()
        self.local_types = {}
        return ast.Func(name=name, params=params, body=body, returns=returns, line=line)

    def type_annotation(self):
        if not self.accept(":"):
            return ""
        name = self.expect_name().text
        if self.namespace + name in self.records:
            name = self.namespace + name
        if name not in self.records:
            raise ParseError(self.where(), "unknown record type")
        return name

    def record_size(self):
        self.expect("sizeof")
        self.expect("(")
        name = self.expect_name().text
        self.expect(")")
        if self.namespace + name in self.records:
            name = self.namespace + name
        if name not in self.records:
            raise ParseError(self.where(), "unknown record type")
        return len(self.records[name])

    def global_variable(self) -> ast.Global:
        line = self.expect("var").line
        name = self.declaration_name()
        size, initial = 1, []
        if self.accept("["):
            size = self.constant_expression()
            self.expect("]")
        record_type = self.type_annotation()
        self.bindings[name] = record_type
        if record_type:
            if size < 1:
                raise ParseError(self.where(), "record array size must be positive")
            size *= len(self.records[record_type])
            if self.looking_at("="):
                raise ParseError(self.where(), "record storage does not accept an initializer")
        if self.accept("="):
            if self.token.kind == "string":
                text = self.advance().value
                initial = [ord(c) for c in text] + [0]
                size = max(size, len(initial))
            elif self.accept("{"):
                while not self.looking_at("}"):
                    initial.append(self.constant_expression())
                    if not self.accept(","):
                        break
                self.expect("}")
                size = max(size, len(initial))
            else:
                initial = [self.constant_expression()]
        return ast.Global(name=name, size=size, initial=initial, line=line, record_type=record_type)

    def constant(self) -> ast.Const:
        line = self.expect("const").line
        name = self.declaration_name()
        self.expect("=")
        value = self.constant_expression()
        self.constants[name] = value
        return ast.Const(name=name, value=value, line=line)

    def extern(self) -> ast.Extern:
        line = self.expect("extern").line
        is_function = self.accept("func") is not None
        if not is_function:
            self.expect("var")
        return ast.Extern(name=self.declaration_name(), is_function=is_function, line=line)

    def constant_expression(self) -> int:
        """Literals, named constants, and simple arithmetic on them.

        Times binds tighter than plus, as it does in an expression anywhere
        else. It did not, once: `A + B * C` folded left to right and a layout
        constant quietly came out a hundred pixels along from where it was
        written to be. Two ways to read one expression is one too many.
        """

        def operand() -> int:
            token = self.token
            if self.looking_at("sizeof"):
                return self.record_size()
            if token.kind == "number":
                return self.advance().value
            if token.kind == "name":
                name = self.expect_name().text
                if name in self.constants:
                    return self.constants[name]
            raise ParseError(self.where(), f"expected a constant, found {token.text or 'end'}")

        def product() -> int:
            value = operand()
            while self.looking_at("*"):
                self.advance()
                value = value * operand()
            return value

        value = product()
        while self.looking_at("+", "-"):
            op = self.advance().text
            right = product()
            value = value + right if op == "+" else value - right
        return value

    # ─── statements ────────────────────────────────────────────────────────

    def block(self) -> list:
        self.expect("{")
        body = []
        while not self.looking_at("}"):
            if self.token.kind == "eof":
                raise ParseError(self.where(), "unclosed block")
            body.append(self.statement())
        self.expect("}")
        return body

    def statement(self):
        token = self.token
        if self.looking_at("{"):
            return ast.Block(body=self.block(), line=token.line)

        if self.looking_at("let", "var"):
            mutable = self.advance().text == "var"
            name = self.expect_name().text
            size = 0
            if self.accept("["):
                size = self.constant_expression()
                self.expect("]")
                if not mutable or size < 1 or size > 88560:
                    raise ParseError(self.where(), "local arrays require var and 1..88560 words")
            record_type = self.type_annotation()
            if record_type and (size or not self.looking_at("=")):
                if not mutable:
                    raise ParseError(self.where(), "record storage requires var")
                size = (size or 1) * len(self.records[record_type])
            if size:
                self.local_types[name] = record_type
                self.accept(";")
                return ast.Let(name=name, mutable=True, size=size, line=token.line)
            self.expect("=")
            value = self.expression()
            self.local_types[name] = record_type
            self.accept(";")
            return ast.Let(name=name, value=value, mutable=mutable, line=token.line)

        if self.looking_at("return"):
            self.advance()
            # A bare `return` ends at a block, a semicolon, or the next branch
            # arm — those labels are keywords, so they can never begin a value.
            end_of_statement = self.looking_at("}", ";", "neg", "zero", "pos")
            value = None if end_of_statement else self.expression()
            self.accept(";")
            return ast.Return(value=value, line=token.line)

        if self.looking_at("if"):
            return self.if_statement()

        if self.looking_at("while"):
            self.advance()
            condition = self.expression()
            return ast.While(condition=condition, body=self.block(), line=token.line)

        if self.looking_at("branch"):
            return self.branch_statement()

        if self.looking_at("break"):
            self.advance()
            self.accept(";")
            return ast.Break(line=token.line)

        if self.looking_at("continue"):
            self.advance()
            self.accept(";")
            return ast.Continue(line=token.line)

        if self.looking_at("asm"):
            self.advance()
            if self.token.kind != "string":
                raise ParseError(self.where(), "asm takes a string")
            text = self.advance().value
            self.accept(";")
            return ast.Asm(text=text, line=token.line)

        # Otherwise an expression, possibly an assignment.
        target = self.expression()
        if self.accept("="):
            value = self.expression()
            self.accept(";")
            return ast.Assign(target=target, value=value, line=token.line)
        self.accept(";")
        return ast.ExprStatement(value=target, line=token.line)

    def if_statement(self) -> ast.If:
        line = self.expect("if").line
        condition = self.expression()
        then = self.block()
        otherwise = []
        if self.accept("else"):
            otherwise = [self.if_statement()] if self.looking_at("if") else self.block()
        return ast.If(condition=condition, then=then, otherwise=otherwise, line=line)

    def branch_statement(self) -> ast.Branch:
        """`branch x { neg: ... zero: ... pos: ... }` — one BR3, three arms.

        Arms may appear in any order and any may be omitted; a missing arm
        falls through to whatever follows.
        """
        line = self.expect("branch").line
        value = self.expression()
        self.expect("{")
        arms: dict[str, list] = {}
        while not self.looking_at("}"):
            arm = self.expect("neg", "zero", "pos").text
            if arm in arms:
                raise ParseError(self.where(), f"branch has two {arm} arms")
            self.expect(":")
            body = []
            while not self.looking_at("neg", "zero", "pos", "}"):
                if self.token.kind == "eof":
                    raise ParseError(self.where(), "unclosed branch")
                body.append(self.statement())
            arms[arm] = body
        self.expect("}")
        return ast.Branch(
            value=value,
            negative=arms.get("neg", []),
            zero=arms.get("zero", []),
            positive=arms.get("pos", []),
            line=line,
        )

    # ─── expressions ───────────────────────────────────────────────────────

    def expression(self, level: int = 0):
        if level >= len(PRECEDENCE):
            return self.unary()
        left = self.expression(level + 1)
        while self.token.kind == "op" and self.token.text in PRECEDENCE[level]:
            token = self.advance()
            right = self.expression(level + 1)
            left = ast.Binary(op=token.text, left=left, right=right, line=token.line)
        return left

    def unary(self):
        token = self.token
        if self.looking_at("-", "!"):
            self.advance()
            return ast.Unary(op=token.text, operand=self.unary(), line=token.line)
        if self.looking_at("&"):
            self.advance()
            return ast.AddressOf(target=self.unary(), line=token.line)
        if self.looking_at("@"):
            # `@p` reads the word at p. Spelled with a distinct symbol rather
            # than reusing `*`, which would be ambiguous with multiplication in
            # a language with no declared pointer types.
            self.advance()
            return ast.Deref(address=self.unary(), line=token.line)
        return self.postfix()

    def postfix(self):
        node = self.primary()
        while True:
            if self.looking_at("["):
                token = self.advance()
                offset = self.expression()
                self.expect("]")
                if node.record_type:
                    width = len(self.records[node.record_type]) * 3
                    step = ast.Binary(op="*", left=offset, right=ast.Number(value=width, line=token.line), line=token.line)
                    node = ast.Binary(op="+", left=node, right=step, line=token.line, record_type=node.record_type)
                else:
                    node = ast.Index(base=node, offset=offset, line=token.line)
            elif self.accept("."):
                field = self.expect_name()
                members = self.records.get(node.record_type, [])
                if field.text not in members:
                    raise ParseError(self.where(field), "unknown record field or untyped base")
                node = ast.Index(base=node, offset=ast.Number(value=members.index(field.text), line=field.line), line=field.line)
            else:
                return node

    def primary(self):
        token = self.token
        if self.looking_at("sizeof"):
            return ast.Number(value=self.record_size(), line=token.line)
        if token.kind == "number":
            self.advance()
            return ast.Number(value=token.value, line=token.line)
        if token.kind == "string":
            self.advance()
            return ast.StringLit(value=token.value, line=token.line)
        if token.kind == "name":
            token = self.expect_name()
            if self.looking_at("("):
                self.advance()
                args = []
                while not self.looking_at(")"):
                    args.append(self.expression())
                    if not self.accept(","):
                        break
                self.expect(")")
                return ast.Call(callee=token.text, args=args, line=token.line)
            return ast.Name(name=token.text, line=token.line,
                            record_type=self.local_types.get(token.text, self.bindings.get(token.text, "")))
        if self.looking_at("("):
            self.advance()
            inner = self.expression()
            self.expect(")")
            return inner
        raise ParseError(self.where(), f"expected an expression, found {token.text or 'end'}")


def stamp(node, filename: str) -> None:
    """Record which file every node came from."""
    if isinstance(node, ast.Node):
        node.file = filename
        for value in vars(node).values():
            stamp(value, filename)
    elif isinstance(node, list):
        for item in node:
            stamp(item, filename)


def parse(source: str, filename: str = "<input>", constants: dict | None = None,
          records=None, bindings=None) -> ast.Program:
    tree = Parser(source, filename, constants, records, bindings).parse()
    stamp(tree, filename)
    return tree


# A build worker repeatedly compiles runtime files under different declarations.
# Cache only private trees consumed read-only by code generation. Public parse()
# still returns a fresh mutable tree. A file may both read and define a name.
_ABSENT = object()


class _Scope:
    """Track the parser's incoming dependencies and outgoing declarations."""

    def __init__(self, parent):
        self.parent = parent
        self.reads = {}
        self.writes = {}

    def get(self, name, default=None):
        if name in self.writes:
            return self.writes[name]
        # A missing type binding and an untyped global both yield "".
        # Membership tests still distinguish absence via _ABSENT.
        value = self.parent.get(name, default)
        if name in self.reads and self.reads[name][0] is not default:
            # Multiple lookup styles require exact presence and value.
            self.reads[name] = (_ABSENT, self.parent.get(name, _ABSENT))
        else:
            self.reads[name] = (default, value)
        return value

    def __contains__(self, name):
        return self.get(name, _ABSENT) is not _ABSENT

    def __getitem__(self, name):
        value = self.get(name, _ABSENT)
        if value is _ABSENT:
            raise KeyError(name)
        return value

    def __setitem__(self, name, value):
        self.writes[name] = value


_parsed = OrderedDict()
_cache_lock = Lock()


def _parse_for_codegen(source, filename, constants, records, bindings):
    # Bound the retained source and tree count per worker. Large one-off
    # files do not evict the libraries used by the next compilation.
    if len(source) > 65536:
        return parse(source, filename, constants, records, bindings), {}
    key = filename, source
    tables = constants, records, bindings
    with _cache_lock:
        entry = _parsed.get(key)
        if entry is not None:
            _parsed.move_to_end(key)
    if entry is not None:
        parsed, dependencies, changes = entry
        if all(table.get(name, default) == value
               for table, reads in zip(tables, dependencies)
               for name, (default, value) in reads.items()):
            for table, writes in zip(tables, changes):
                table.update(writes)
            return parsed

    scopes = [_Scope(table) for table in tables]
    tree = parse(source, filename, *scopes)
    # Keep just the observed values, never an entire earlier unit's scope.
    dependencies = [scope.reads for scope in scopes]
    changes = [scope.writes for scope in scopes]
    for table, writes in zip(tables, changes):
        table.update(writes)
    # Function analysis belongs to this particular parse. A new tree must
    # start empty even if its file and function names have not changed.
    parsed = tree, {}
    with _cache_lock:
        _parsed[key] = parsed, dependencies, changes
        if len(_parsed) > 16:
            _parsed.popitem(last=False)
    return parsed
