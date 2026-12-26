"""prettyrelax: reformat relaxed JSON to fit a line width.

Documents are separated by lines containing only "---". A document may start
with option lines such as "@width 30", "@indent 4" and "@sort". The input
allows comments, trailing commas, bare keys and single-quoted strings; the
output is strict JSON, with comments kept as // lines.

Layout follows Wadler's "prettier printer": build an abstract document, then
let each group go flat if it fits.
"""
from __future__ import annotations

import json
import re
import sys
from abc import ABC
from dataclasses import dataclass, field, replace
from functools import singledispatch
from typing import Iterator, NoReturn


# The document algebra

class Doc(ABC):
    def __add__(self, other: Doc) -> Doc:
        return Concat((self, other))


@dataclass(frozen=True)
class Text(Doc):
    value: str


@dataclass(frozen=True)
class Line(Doc):
    """A space when flat, a newline when broken."""
    flat: str = " "


@dataclass(frozen=True)
class HardLine(Doc):
    pass


@dataclass(frozen=True)
class Concat(Doc):
    parts: tuple[Doc, ...]


@dataclass(frozen=True)
class Nest(Doc):
    amount: int
    body: Doc


@dataclass(frozen=True)
class Group(Doc):
    body: Doc


Command = tuple[int, bool, Doc]  # (indentation, flat mode, document)


def fits(room: int, stack: list[Command]) -> bool:
    pending = list(stack)
    while room >= 0 and pending:
        indent, flat, doc = pending.pop()
        match doc:
            case Text(value):
                room -= len(value)
            case Line(spacing) if flat:
                room -= len(spacing)
            case Line() | HardLine():
                return not flat
            case Concat(parts):
                pending.extend((indent, flat, p) for p in reversed(parts))
            case Nest(amount, body):
                pending.append((indent + amount, flat, body))
            case Group(body):
                pending.append((indent, flat, body))
    return room >= 0


def layout(doc: Doc, width: int) -> Iterator[str]:
    column = 0
    stack: list[Command] = [(0, False, doc)]
    while stack:
        indent, flat, current = stack.pop()
        match current:
            case Text(value):
                column += len(value)
                yield value
            case Line(spacing) if flat:
                column += len(spacing)
                yield spacing
            case Line() | HardLine():
                column = indent
                yield "\n" + " " * indent
            case Concat(parts):
                stack.extend((indent, flat, p) for p in reversed(parts))
            case Nest(amount, body):
                stack.append((indent + amount, flat, body))
            case Group(body):
                attempt = (indent, True, body)
                if flat or (not has_hard_line(body) and fits(width - column, [attempt])):
                    stack.append(attempt)
                else:
                    stack.append((indent, False, body))


def has_hard_line(doc: Doc) -> bool:
    match doc:
        case HardLine():
            return True
        case Concat(parts):
            return any(map(has_hard_line, parts))
        case Nest(_, body) | Group(body):
            return has_hard_line(body)
    return False


# Parsed values

@dataclass
class Node:
    comments: list[str] = field(default_factory=list, kw_only=True)


@dataclass
class Scalar(Node):
    value: str | int | float | bool | None


@dataclass
class Array(Node):
    items: list[Node]
    dangling: list[str]


@dataclass
class Object(Node):
    members: list[tuple[str, Node]]
    dangling: list[str]


class ParseError(Exception):
    pass


@dataclass
class Token:
    kind: str
    text: str
    line: int


SCANNER = re.compile(
    r"""(?P<space>\s+)
      | (?P<comment>//[^\n]*|/\*.*?\*/)
      | (?P<string>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')
      | (?P<number>-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?(?![\w.]))
      | (?P<word>[A-Za-z_$][\w$-]*)
      | (?P<punct>[{}\[\]:,])
      | (?P<bad>.)""",
    re.X | re.S,
)

ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "/": "/",
           "\\": "\\", '"': '"', "'": "'"}
LITERALS = {"true": True, "false": False, "null": None}
MAX_NESTING = 50


def scan(source: str, first_line: int) -> Iterator[Token]:
    line = first_line
    for match in SCANNER.finditer(source):
        kind, text = match.lastgroup or "bad", match[0]
        if kind == "bad":
            what = "unterminated string" if text in "\"'" else f"stray {text!r}"
            raise ParseError(f"line {line}: {what}")
        if kind != "space":
            yield Token(kind, text, line)
        line += text.count("\n")
    yield Token("end", "", line)


def unquote(token: Token) -> str:
    def decode(match: re.Match[str]) -> str:
        code = match[1]
        if code.startswith("u") and len(code) == 5:
            return chr(int(code[1:], 16))
        if code not in ESCAPES:
            raise ParseError(f"line {token.line}: bad escape \\{code}")
        return ESCAPES[code]

    return re.sub(r"\\(u[0-9a-fA-F]{4}|.)", decode, token.text[1:-1])


class Reader:
    def __init__(self, tokens: Iterator[Token]) -> None:
        self.tokens = tokens
        self.comments: list[str] = []
        self.depth = 0
        self.token = self._next()

    def _next(self) -> Token:
        for token in self.tokens:
            if token.kind != "comment":
                return token
            body = token.text[2:] if token.text.startswith("//") else token.text[2:-2]
            self.comments.extend(s.strip() for s in body.strip().split("\n"))
        raise ParseError("read past the end")

    def advance(self) -> Token:
        token = self.token
        if token.kind != "end":
            self.token = self._next()
        return token

    def fail(self, expected: str) -> NoReturn:
        found = repr(self.token.text) if self.token.text else "end of document"
        raise ParseError(f"line {self.token.line}: expected {expected}, found {found}")

    def take_comments(self) -> list[str]:
        taken, self.comments = self.comments, []
        return taken

    def value(self) -> Node:
        comments = self.take_comments()
        token = self.token
        node: Node
        match token.kind, token.text:
            case "punct", "[" | "{":
                self.depth += 1
                if self.depth > MAX_NESTING:
                    raise ParseError(f"line {token.line}: nested too deeply")
                node = self.array() if token.text == "[" else self.object()
                self.depth -= 1
            case "string", _:
                node = Scalar(unquote(self.advance()))
            case "number", text:
                self.advance()
                node = Scalar(float(text) if set(text) & set(".eE") else int(text))
            case "word", text if text in LITERALS:
                self.advance()
                node = Scalar(LITERALS[text])
            case _:
                self.fail("a value")
        node.comments = comments
        return node

    def entries(self, closer: str) -> Iterator[None]:
        """Drive a comma-separated list, leaving each entry to the caller."""
        self.advance()
        while self.token.text != closer:
            yield
            if self.token.text == ",":
                self.advance()
            elif self.token.text != closer:
                self.fail(f"',' or {closer!r}")

    def array(self) -> Array:
        items = [self.value() for _ in self.entries("]")]
        dangling = self.take_comments()
        self.advance()
        return Array(items, dangling)

    def object(self) -> Object:
        members: dict[str, Node] = {}
        for _ in self.entries("}"):
            before = self.take_comments()
            if self.token.kind not in ("string", "word"):
                self.fail("a key")
            token = self.advance()
            key = unquote(token) if token.kind == "string" else token.text
            if key in members:
                raise ParseError(f"line {token.line}: duplicate key {key!r}")
            if self.token.text != ":":
                self.fail("':'")
            self.advance()
            node = self.value()
            node.comments = before + node.comments
            members[key] = node
        dangling = self.take_comments()
        self.advance()
        return Object(list(members.items()), dangling)


# Turning values into documents

@dataclass(frozen=True)
class Options:
    width: int = 60
    indent: int = 2
    sort: bool = False


def comment_docs(comments: list[str]) -> Doc:
    return Concat(tuple(Text(f"// {c}".rstrip()) + HardLine() for c in comments))


def quote(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


@singledispatch
def to_doc(node: Node, options: Options) -> Doc:
    raise TypeError(type(node).__name__)


@to_doc.register
def _(node: Scalar, options: Options) -> Doc:
    value = node.value
    return Text(quote(value) if isinstance(value, str) else json.dumps(value))


def bracket(opening: str, entries: list[tuple[list[str], Doc]], dangling: list[str],
            closing: str, options: Options) -> Doc:
    if not entries and not dangling:
        return Text(opening + closing)
    inner: list[Doc] = []
    for position, (comments, body) in enumerate(entries):
        inner += [Line("" if position == 0 else " "), comment_docs(comments), body]
        if position < len(entries) - 1:
            inner.append(Text(","))
    for comment in dangling:
        inner += [HardLine(), Text(f"// {comment}")]
    return Group(Concat((
        Text(opening),
        Nest(options.indent, Concat(tuple(inner))),
        Line(""),
        Text(closing),
    )))


@to_doc.register
def _(node: Array, options: Options) -> Doc:
    entries = [(item.comments, to_doc(item, options)) for item in node.items]
    return bracket("[", entries, node.dangling, "]", options)


@to_doc.register
def _(node: Object, options: Options) -> Doc:
    members = sorted(node.members, key=lambda m: m[0]) if options.sort else node.members
    entries = [
        (value.comments, Text(f"{quote(key)}: ") + to_doc(value, options))
        for key, value in members
    ]
    return bracket("{", entries, node.dangling, "}", options)


def read_options(lines: list[str], options: Options) -> tuple[Options, int]:
    used = 0
    for line in lines:
        if not line.startswith("@"):
            break
        name, _, argument = line[1:].strip().partition(" ")
        match name, argument.strip():
            case "width", n if n.isdecimal() and 10 <= int(n) <= 200:
                options = replace(options, width=int(n))
            case "indent", n if n.isdecimal() and int(n) <= 8:
                options = replace(options, indent=int(n))
            case "sort", "":
                options = replace(options, sort=True)
            case _:
                print(f"ignoring option {line!r}")
        used += 1
    return options, used


def format_document(lines: list[str], first_line: int) -> str:
    options, used = read_options(lines, Options())
    source = "\n".join(lines[used:])
    reader = Reader(scan(source, first_line + used))
    if reader.token.kind == "end":
        raise ParseError(f"line {first_line}: empty document")
    root = reader.value()
    if reader.token.kind != "end":
        reader.fail("end of document")
    doc = comment_docs(root.comments) + to_doc(root, options)
    for comment in reader.take_comments():
        doc = doc + HardLine() + Text(f"// {comment}")
    return "".join(layout(doc, options.width))


def documents(lines: list[str]) -> Iterator[tuple[int, list[str]]]:
    start = 0
    for index, line in enumerate([*lines, "---"]):
        if line.strip() == "---":
            yield start + 1, lines[start:index]
            start = index + 1


def main() -> None:
    good = bad = 0
    for number, (first_line, lines) in enumerate(documents(sys.stdin.read().splitlines()), 1):
        print(f"--- document {number}")
        try:
            print(format_document(lines, first_line))
            good += 1
        except ParseError as exc:
            print(f"error: {exc}")
            bad += 1
    print(f"--- {good} formatted, {bad} rejected")


if __name__ == "__main__":
    main()
