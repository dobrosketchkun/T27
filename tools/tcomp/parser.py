"""Recursive descent, with precedence climbing for expressions."""

from __future__ import annotations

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
        self, source: str, filename: str = "<input>", constants: dict | None = None
    ) -> None:
        self.filename = filename
        self.tokens: list[Token] = tokenize(source, filename)
        self.at = 0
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
        return self.advance()

    # ─── program ───────────────────────────────────────────────────────────

    def parse(self) -> ast.Program:
        declarations = []
        while self.token.kind != "eof":
            declarations.append(self.declaration())
        return ast.Program(declarations=declarations)

    def declaration(self):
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
        line = self.expect("func").line
        name = self.expect_name().text
        self.expect("(")
        params = []
        while not self.looking_at(")"):
            param = self.expect_name()
            params.append(ast.Param(name=param.text, line=param.line))
            if not self.accept(","):
                break
        self.expect(")")
        returns = self.accept("->") is not None
        if returns:
            self.expect("word")
        return ast.Func(name=name, params=params, body=self.block(), returns=returns, line=line)

    def global_variable(self) -> ast.Global:
        line = self.expect("var").line
        name = self.expect_name().text
        size, initial = 1, []
        if self.accept("["):
            size = self.constant_expression()
            self.expect("]")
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
        return ast.Global(name=name, size=size, initial=initial, line=line)

    def constant(self) -> ast.Const:
        line = self.expect("const").line
        name = self.expect_name().text
        self.expect("=")
        value = self.constant_expression()
        self.constants[name] = value
        return ast.Const(name=name, value=value, line=line)

    def extern(self) -> ast.Extern:
        line = self.expect("extern").line
        is_function = self.accept("func") is not None
        if not is_function:
            self.expect("var")
        return ast.Extern(name=self.expect_name().text, is_function=is_function, line=line)

    def constant_expression(self) -> int:
        """Literals, named constants, and simple arithmetic on them.

        Times binds tighter than plus, as it does in an expression anywhere
        else. It did not, once: `A + B * C` folded left to right and a layout
        constant quietly came out a hundred pixels along from where it was
        written to be. Two ways to read one expression is one too many.
        """

        def operand() -> int:
            token = self.token
            if token.kind == "number":
                return self.advance().value
            if token.kind == "name" and token.text in self.constants:
                return self.constants[self.advance().text]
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
            if self.accept("["):
                size = self.constant_expression()
                self.expect("]")
                if not mutable or size < 1 or size > 88560:
                    raise ParseError(self.where(), "local arrays require var and 1..88560 words")
                self.accept(";")
                return ast.Let(name=name, mutable=True, size=size, line=token.line)
            self.expect("=")
            value = self.expression()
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
                node = ast.Index(base=node, offset=offset, line=token.line)
            else:
                return node

    def primary(self):
        token = self.token
        if token.kind == "number":
            self.advance()
            return ast.Number(value=token.value, line=token.line)
        if token.kind == "string":
            self.advance()
            return ast.StringLit(value=token.value, line=token.line)
        if token.kind == "name":
            self.advance()
            if self.looking_at("("):
                self.advance()
                args = []
                while not self.looking_at(")"):
                    args.append(self.expression())
                    if not self.accept(","):
                        break
                self.expect(")")
                return ast.Call(callee=token.text, args=args, line=token.line)
            return ast.Name(name=token.text, line=token.line)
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


def parse(source: str, filename: str = "<input>", constants: dict | None = None) -> ast.Program:
    tree = Parser(source, filename, constants).parse()
    stamp(tree, filename)
    return tree
