"""Formatter for a small brace language, in the spirit of gofmt.

The first line may be `#width N`.  The rest of the input is source code:
functions, let / return / if / while / for statements, expressions with calls,
indexing, lists, records and lambdas, and // comments.  The program prints the
code in a canonical layout.  Layout uses Wadler's algebra: a document describes
where lines may break, and a group is flattened when it fits the page.
"""

from __future__ import annotations

import re
import sys
from typing import NamedTuple, Union


# ------------------------------------------------------------- documents

class Text(NamedTuple):
    value: str


class Line(NamedTuple):
    flat: str | None        # what the break becomes in a flat group; None = always break


class Nest(NamedTuple):
    body: Doc


class Group(NamedTuple):
    body: Doc


class IfBroken(NamedTuple):
    value: str              # printed only when the enclosing group is broken


class Concat(NamedTuple):
    parts: tuple[Doc, ...]


Doc = Union[Text, Line, Nest, Group, IfBroken, Concat]

SOFT, SPACE, HARD = Line(""), Line(" "), Line(None)
INDENT = 4


def cat(*parts: Doc | str) -> Doc:
    return Concat(tuple(Text(p) if isinstance(p, str) else p for p in parts))


def join(separator: Doc, docs: list[Doc]) -> Doc:
    parts: list[Doc] = []
    for doc in docs:
        parts += [separator, doc] if parts else [doc]
    return Concat(tuple(parts))


def fits(room: int, doc: Doc, rest: list[tuple[int, bool, Doc]]) -> bool:
    """Would `doc`, set flat, and whatever follows it on the line fit in `room`?"""
    pending = [(0, True, doc)]
    index = len(rest)
    while room >= 0:
        if not pending:
            if index == 0:
                return True
            index -= 1
            pending.append(rest[index])
        _, flat, item = pending.pop()
        match item:
            case Text(value):
                room -= len(value)
            case Line(instead):
                if not flat:
                    return True
                if instead is None:
                    return False
                room -= len(instead)
            case IfBroken(value):
                room -= 0 if flat else len(value)
            case Nest(body) | Group(body):
                pending.append((0, flat, body))
            case Concat(parts):
                pending.extend((0, flat, part) for part in reversed(parts))
    return False


def render(doc: Doc, width: int) -> str:
    out: list[str] = []
    column = 0
    stack: list[tuple[int, bool, Doc]] = [(0, False, doc)]
    while stack:
        indent, flat, item = stack.pop()
        match item:
            case Text(value):
                out.append(value)
                column += len(value)
            case Line(instead):
                if flat and instead is not None:
                    out.append(instead)
                    column += len(instead)
                else:
                    out.append("\n" + " " * indent)
                    column = indent
            case IfBroken(value):
                if not flat:
                    out.append(value)
            case Nest(body):
                stack.append((indent + INDENT, flat, body))
            case Group(body):
                stack.append((indent, flat or fits(width - column, body, stack), body))
            case Concat(parts):
                stack.extend((indent, flat, part) for part in reversed(parts))
    return "\n".join(line.rstrip() for line in "".join(out).split("\n"))


# ---------------------------------------------------------------- lexing

class Token(NamedTuple):
    kind: str
    value: str
    line: int
    blank_before: bool      # an empty line preceded it in the source
    own_line: bool          # it is the first token on its line


class SyntaxProblem(Exception):
    pass


LEXER = re.compile(r"""
    (?P<comment>//[^\n]*) | (?P<space>[ \t\r]+) | (?P<newline>\n)
  | (?P<number>\d+(?:\.\d+)?) | (?P<string>"(?:\\.|[^"\\\n])*")
  | (?P<word>[A-Za-z_]\w*)
  | (?P<op>=>|==|!=|<=|>=|&&|\|\||[-+*/%<>=!(){}\[\],;:.])
""", re.X)
KEYWORDS = {"fn", "let", "return", "if", "else", "while", "for", "in"}


def lex(source: str) -> list[Token]:
    tokens: list[Token] = []
    pos, line, newlines = 0, 1, 1
    while pos < len(source):
        match = LEXER.match(source, pos)
        if not match:
            raise SyntaxProblem(f"line {line}: unexpected character {source[pos]!r}")
        pos = match.end()
        kind = match.lastgroup or ""
        if kind == "newline":
            line += 1
            newlines += 1
        elif kind != "space":
            value = match[0]
            if value in KEYWORDS:
                kind = "keyword"
            tokens.append(Token(kind, value.rstrip(), line, newlines > 1 and bool(tokens), newlines > 0))
            newlines = 0
    tokens.append(Token("end", "end of file", line, False, True))
    return tokens


# --------------------------------------------------- parsing to documents

PRECEDENCE = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 4, "<=": 4, ">": 4, ">=": 4,
              "+": 5, "-": 5, "*": 6, "/": 6, "%": 6}
UNARY, POSTFIX = 7, 8


class Formatter:
    """Recursive-descent parser whose methods return documents.

    Expression methods return (precedence, document), so that parentheses the
    author wrote are kept only where the meaning depends on them.
    """

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0
        self.trailing: list[str] = []       # comments waiting for the end of the line

    @property
    def token(self) -> Token:
        while self.tokens[self.pos].kind == "comment":
            self.trailing.append(self.tokens[self.pos].value)
            self.pos += 1
        return self.tokens[self.pos]

    def at(self, *values: str) -> bool:
        return self.token.value in values and self.token.kind in ("op", "keyword")

    def accept(self, value: str) -> bool:
        if self.at(value):
            self.pos += 1
            return True
        return False

    def expect(self, value: str) -> None:
        if not self.accept(value):
            raise SyntaxProblem(f"line {self.token.line}: expected {value!r}, found {self.token.value!r}")

    def word(self) -> str:
        token = self.token
        if token.kind != "word":
            raise SyntaxProblem(f"line {token.line}: expected a name, found {token.value!r}")
        self.pos += 1
        return token.value

    # statements ---------------------------------------------------------

    def program(self) -> Doc:
        return self.statements(None)

    def statements(self, closer: str | None) -> Doc:
        """Statements up to `closer`, keeping comments and single blank lines."""
        parts: list[Doc] = []
        while True:
            raw = self.tokens[self.pos]
            if raw.kind == "end" or (raw.kind == "op" and raw.value == closer):
                return Concat(tuple(parts))
            if parts:
                parts.append(HARD)
                if raw.blank_before:
                    parts.append(HARD)
            if raw.kind == "comment":
                self.pos += 1
                parts.append(Text(tidy_comment(raw.value)))
                continue
            doc = self.statement()
            following = self.tokens[self.pos]
            if following.kind == "comment" and not following.own_line:
                self.trailing.append(following.value)
                self.pos += 1
            notes = "".join("  " + tidy_comment(c) for c in self.trailing)
            self.trailing.clear()
            parts += [doc, Text(notes)]

    def statement(self) -> Doc:
        if self.accept("fn"):
            name = self.word()
            return cat("fn ", name, self.parameters(), " ", self.block())
        if self.accept("while"):
            return cat("while ", self.condition(), " ", self.block())
        if self.accept("for"):
            name = self.word()
            self.expect("in")
            return cat("for ", name, " in ", self.condition(), " ", self.block())
        if self.accept("if"):
            return self.if_statement()
        if self.accept("let"):
            name = self.word()
            self.expect("=")
            doc = cat("let ", name, " =", self.value())
        elif self.accept("return"):
            doc = cat("return") if self.at(";") else cat("return ", self.expression())
        else:
            doc = self.expression()
            if self.accept("="):
                doc = cat(doc, " =", self.value())
        self.expect(";")
        return cat(doc, ";")

    def if_statement(self) -> Doc:
        doc = cat("if ", self.condition(), " ", self.block())
        if self.accept("else"):
            follow = self.if_statement() if self.accept("if") else self.block()
            doc = cat(doc, " else ", follow)
        return doc

    def condition(self) -> Doc:
        """A header expression; parentheses around the whole of it are dropped."""
        return self.expression()

    def value(self) -> Doc:
        """The right-hand side of an assignment, moved down only if it is an operator chain."""
        level, doc = self.binary(1)
        if level < UNARY:
            return Group(Nest(cat(SPACE, doc)))
        return cat(" ", doc)

    def block(self) -> Doc:
        self.expect("{")
        opening = self.tokens[self.pos]
        note = ""
        if opening.kind == "comment" and not opening.own_line:
            note = "  " + tidy_comment(opening.value)
            self.pos += 1
        body = self.statements("}")
        self.expect("}")
        if body == Concat(()):
            return cat("{", note, HARD, "}") if note else cat("{}")
        return cat("{", note, Nest(cat(HARD, body)), HARD, "}")

    def parameters(self) -> Doc:
        self.expect("(")
        return self.listing("(", ")", lambda: Text(self.word()))

    def listing(self, opener: str, closer: str, item, padding: Line = SOFT) -> Doc:
        """Comma-separated items, one per line with a trailing comma when broken."""
        items: list[Doc] = []
        while not self.accept(closer):
            if items:
                self.expect(",")
                if self.accept(closer):
                    break
            items.append(item())
        if not items:
            return Text(opener + closer)
        body = join(cat(",", SPACE), items)
        return Group(cat(opener, Nest(cat(padding, body)), IfBroken(","), padding, closer))

    # expressions --------------------------------------------------------

    def expression(self) -> Doc:
        return self.binary(1)[1]

    def binary(self, floor: int) -> tuple[int, Doc]:
        level, doc = self.unary()
        while self.token.kind == "op" and PRECEDENCE.get(self.token.value, 0) >= floor:
            strength = PRECEDENCE[self.token.value]
            if level < strength:
                doc = wrap(doc)
            parts = [doc]
            # A run of operators of one strength is a single group that breaks together.
            while self.token.kind == "op" and PRECEDENCE.get(self.token.value) == strength:
                op = self.token.value
                self.pos += 1
                right_level, right = self.binary(strength + 1)
                if right_level <= strength:
                    right = wrap(right)
                parts += [SPACE, Text(op + " "), right]
            level, doc = strength, Group(Concat(tuple(parts)))
        return level, doc

    def unary(self) -> tuple[int, Doc]:
        for op in "-!":
            if self.accept(op):
                level, doc = self.unary()
                return UNARY, cat(op, doc if level >= UNARY else wrap(doc))
        return self.postfix()

    def postfix(self) -> tuple[int, Doc]:
        level, doc = self.primary()
        while self.at("(", "[", "."):
            if level < POSTFIX:
                level, doc = POSTFIX, wrap(doc)
            if self.accept("("):
                doc = cat(doc, self.listing("(", ")", self.expression))
            elif self.accept("["):
                doc = cat(doc, "[", self.expression(), "]")
                self.expect("]")
            else:
                self.expect(".")
                doc = cat(doc, ".", self.word())
        return level, doc

    def primary(self) -> tuple[int, Doc]:
        token = self.token
        self.pos += 1
        match token:
            case Token("number" | "string" | "word"):
                return POSTFIX, Text(token.value)
            case Token("op", "("):
                level, doc = self.binary(1)
                self.expect(")")
                return level, doc
            case Token("op", "["):
                return POSTFIX, self.listing("[", "]", self.expression)
            case Token("op", "{"):
                return POSTFIX, self.listing("{", "}", self.record_field, SPACE)
            case Token("keyword", "fn"):
                parameters = self.parameters()
                if self.accept("=>"):
                    return 0, cat("fn", parameters, " => ", self.expression())
                return POSTFIX, cat("fn", parameters, " ", self.block())
        raise SyntaxProblem(f"line {token.line}: expected an expression, found {token.value!r}")

    def record_field(self) -> Doc:
        name = self.word()
        return cat(name, ": ", self.expression()) if self.accept(":") else Text(name)


def wrap(doc: Doc) -> Doc:
    return Group(cat("(", Nest(cat(SOFT, doc)), SOFT, ")"))


def tidy_comment(text: str) -> str:
    return re.sub(r"^//(?=[^\s/])", "// ", text)


def main() -> int:
    source = sys.stdin.read()
    width = 80
    if header := re.match(r"#width[ \t]+(\S+)[ \t]*\n", source):
        if not header[1].isdigit() or int(header[1]) < 20:
            print(f"bad width {header[1]!r}: need a number of at least 20")
            return 1
        width = int(header[1])
        source = "\n" + source[header.end():]       # keeps line numbers right
    try:
        formatted = render(Formatter(lex(source)).program(), width)
        again = render(Formatter(lex(formatted)).program(), width)
    except SyntaxProblem as problem:
        print(f"cannot format: {problem}")
        return 1
    print(formatted)
    longest = max(map(len, formatted.split("\n")))
    print(f"// {longest} columns used of {width}; "
          f"{'stable' if again == formatted else 'NOT stable'} when formatted again")
    return 0


if __name__ == "__main__":
    sys.exit(main())
