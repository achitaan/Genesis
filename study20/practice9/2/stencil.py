"""stencil: render small text templates against a JSON context.

Input layout: a JSON object, then any number of templates, each introduced by
a line of the form "=== name". A template that fails is reported and the rest
are still rendered.
"""
from __future__ import annotations

import html
import json
import re
import sys
from collections import ChainMap
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, MutableMapping

Scope = MutableMapping[str, Any]


class TemplateError(Exception):
    def __init__(self, message: str, line: int) -> None:
        super().__init__(f"line {line}: {message}")


@dataclass
class Token:
    kind: str  # "text", "output" or "tag"
    value: str
    line: int


TOKEN_RE = re.compile(r"(\{\{-?.*?-?\}\}|\{%-?.*?-?%\}|\{#.*?#\})", re.S)


def tokenize(source: str) -> list[Token]:
    tokens: list[Token] = []
    line = 1
    trim_next = False
    for index, piece in enumerate(TOKEN_RE.split(source)):
        if index % 2 == 0:
            text = piece.lstrip() if trim_next else piece
            trim_next = False
            for opener in ("{{", "{%", "{#"):
                if opener in text:
                    where = line + piece[: piece.index(opener)].count("\n")
                    raise TemplateError(f"unclosed '{opener}'", where)
            tokens.append(Token("text", text, line))
        elif not piece.startswith("{#"):
            body = piece[2:-2]
            if body.startswith("-"):
                body = body[1:]
                tokens[-1].value = tokens[-1].value.rstrip()
            if body.endswith("-"):
                body = body[:-1]
                trim_next = True
            kind = "output" if piece.startswith("{{") else "tag"
            tokens.append(Token(kind, body.strip(), line))
        line += piece.count("\n")
    return tokens


# Expressions

EXPR_RE = re.compile(
    r"""\s*(?:(?P<number>\d+(?:\.\d+)?)|(?P<string>"[^"]*"|'[^']*')
    |(?P<name>[A-Za-z_]\w*)|(?P<op>==|!=|<=|>=|[<>|:.+\-*/(),]))""",
    re.X,
)

FILTERS: dict[str, Callable[..., Any]] = {
    "upper": lambda v: str(v).upper(),
    "title": lambda v: str(v).title(),
    "length": len,
    "join": lambda v, sep=", ": sep.join(map(str, v)),
    "sort": lambda v, key=None: sorted(v, key=(lambda x: x[key]) if key else None),
    "reverse": lambda v: v[::-1],
    "default": lambda v, other="": other if v in (None, "") else v,
    "money": lambda v: f"{v:,.2f}",
    "pad": lambda v, width: str(v).ljust(int(width)),
    "right": lambda v, width: str(v).rjust(int(width)),
    "escape": lambda v: html.escape(str(v)),
    "sum": lambda v, key=None: sum(x[key] if key else x for x in v),
}


def add(a: Any, b: Any) -> Any:
    if isinstance(a, str) or isinstance(b, str):
        return f"{show(a)}{show(b)}"
    return a + b


BINARY: list[dict[str, Callable[[Any, Any], Any]]] = [
    {"or": lambda a, b: a or b},
    {"and": lambda a, b: a and b},
    {
        "==": lambda a, b: a == b,
        "!=": lambda a, b: a != b,
        "<": lambda a, b: a < b,
        "<=": lambda a, b: a <= b,
        ">": lambda a, b: a > b,
        ">=": lambda a, b: a >= b,
        "in": lambda a, b: a in b,
    },
    {"+": add, "-": lambda a, b: a - b},
    {"*": lambda a, b: a * b, "/": lambda a, b: a / b},
]


class Expression:
    """Parses and evaluates in a single pass over the token list."""

    def __init__(self, source: str, scope: Scope, line: int) -> None:
        self.scope = scope
        self.line = line
        self.items: list[tuple[str, str]] = []
        position = 0
        source = source.rstrip()
        while position < len(source):
            match = EXPR_RE.match(source, position)
            if match is None:
                raise TemplateError(f"bad character in {source!r}", line)
            kind = match.lastgroup or ""
            self.items.append((kind, match[kind]))
            position = match.end()
        self.index = 0

    def peek(self) -> str:
        return self.items[self.index][1] if self.index < len(self.items) else ""

    def take(self, expected: str | None = None) -> tuple[str, str]:
        if self.index >= len(self.items):
            raise TemplateError("unexpected end of expression", self.line)
        item = self.items[self.index]
        if expected is not None and item[1] != expected:
            raise TemplateError(f"expected {expected!r}, got {item[1]!r}", self.line)
        self.index += 1
        return item

    def evaluate(self) -> Any:
        try:
            value = self.filtered()
        except (TypeError, ValueError, KeyError, ZeroDivisionError) as exc:
            raise TemplateError(f"{type(exc).__name__}: {exc}", self.line) from exc
        if self.index < len(self.items):
            raise TemplateError(f"unexpected {self.peek()!r}", self.line)
        return value

    def filtered(self) -> Any:
        value = self.binary(0)
        while self.peek() == "|":
            self.take()
            name = self.take()[1]
            if name not in FILTERS:
                raise TemplateError(f"unknown filter {name!r}", self.line)
            args = []
            while self.peek() == ":":
                self.take()
                args.append(self.atom())
            value = FILTERS[name](value, *args)
        return value

    def binary(self, level: int) -> Any:
        if level == len(BINARY):
            return self.unary()
        value = self.binary(level + 1)
        while self.peek() in BINARY[level]:
            operator = self.take()[1]
            value = BINARY[level][operator](value, self.binary(level + 1))
        return value

    def unary(self) -> Any:
        if self.peek() == "not":
            self.take()
            return not self.unary()
        if self.peek() == "-":
            self.take()
            return -self.unary()
        return self.atom()

    def atom(self) -> Any:
        kind, text = self.take()
        if kind == "number":
            return float(text) if "." in text else int(text)
        if kind == "string":
            return text[1:-1]
        if text == "(":
            value = self.filtered()
            self.take(")")
            return value
        if kind != "name":
            raise TemplateError(f"unexpected {text!r}", self.line)
        if text in ("true", "false", "none"):
            return {"true": True, "false": False, "none": None}[text]
        if text not in self.scope:
            raise TemplateError(f"undefined name {text!r}", self.line)
        value = self.scope[text]
        while self.peek() == ".":
            self.take()
            key = self.take()[1]
            if isinstance(value, dict):
                value = value.get(key)
            elif isinstance(value, list) and key.isdigit() and int(key) < len(value):
                value = value[int(key)]
            else:
                raise TemplateError(f"no attribute {key!r}", self.line)
        return value


def show(value: Any) -> str:
    match value:
        case None:
            return ""
        case bool():
            return "yes" if value else "no"
        case float() if value.is_integer():
            return str(int(value))
        case _:
            return str(value)


# Nodes

@dataclass
class Text:
    value: str

    def render(self, scope: Scope) -> Iterator[str]:
        yield self.value


@dataclass
class Output:
    source: str
    line: int

    def render(self, scope: Scope) -> Iterator[str]:
        yield show(Expression(self.source, scope, self.line).evaluate())


@dataclass
class Branch:
    line: int
    arms: list[tuple[str | None, list[Any]]] = field(default_factory=list)

    def render(self, scope: Scope) -> Iterator[str]:
        for condition, body in self.arms:
            if condition is None or Expression(condition, scope, self.line).evaluate():
                yield from render_all(body, scope)
                return


@dataclass
class Loop:
    line: int
    name: str
    source: str
    body: list[Any]
    empty: list[Any]

    def render(self, scope: Scope) -> Iterator[str]:
        items = Expression(self.source, scope, self.line).evaluate()
        if not isinstance(items, (list, str, dict)):
            raise TemplateError(f"cannot loop over {show(items)!r}", self.line)
        if not items:
            yield from render_all(self.empty, scope)
            return
        for number, item in enumerate(items, 1):
            info = {"index": number, "first": number == 1, "last": number == len(items)}
            inner = ChainMap({self.name: item, "loop": info}, scope)
            yield from render_all(self.body, inner)


@dataclass
class Assign:
    line: int
    name: str
    source: str

    def render(self, scope: Scope) -> Iterator[str]:
        scope[self.name] = Expression(self.source, scope, self.line).evaluate()
        yield ""


def render_all(nodes: list[Any], scope: Scope) -> Iterator[str]:
    for node in nodes:
        yield from node.render(scope)


class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = iter(tokens)

    def block(self, closers: tuple[str, ...], line: int) -> tuple[list[Any], Token | None]:
        nodes: list[Any] = []
        for token in self.tokens:
            if token.kind == "text":
                nodes.append(Text(token.value))
            elif token.kind == "output":
                nodes.append(Output(token.value, token.line))
            else:
                word, _, rest = token.value.partition(" ")
                if word in closers:
                    return nodes, token
                nodes.append(self.tag(word, rest.strip(), token.line))
        if closers:
            raise TemplateError(f"missing {closers[-1]!r}", line)
        return nodes, None

    def tag(self, word: str, rest: str, line: int) -> Any:
        if word == "if":
            node = Branch(line)
            condition: str | None = rest
            closers: tuple[str, ...] = ("elif", "else", "endif")
            while True:
                body, end = self.block(closers, line)
                node.arms.append((condition, body))
                assert end is not None
                word, _, rest = end.value.partition(" ")
                if word == "endif":
                    return node
                condition = rest if word == "elif" else None
                if word == "else":
                    closers = ("endif",)
        if word == "for":
            match = re.fullmatch(r"(\w+)\s+in\s+(.+)", rest)
            if not match:
                raise TemplateError("expected 'for NAME in EXPR'", line)
            body, end = self.block(("else", "endfor"), line)
            empty: list[Any] = []
            if end is not None and end.value == "else":
                empty, _ = self.block(("endfor",), line)
            return Loop(line, match[1], match[2], body, empty)
        if word == "set":
            name, equals, source = rest.partition("=")
            if not equals or not name.strip().isidentifier():
                raise TemplateError("expected 'set NAME = EXPR'", line)
            return Assign(line, name.strip(), source)
        raise TemplateError(f"unknown tag {word!r}", line)


def split_input(text: str) -> tuple[str, list[tuple[str, str]]]:
    parts = re.split(r"^=== *(.*)\n", text, flags=re.M)
    return parts[0], list(zip(parts[1::2], parts[2::2]))


def main() -> int:
    header, templates = split_input(sys.stdin.read())
    try:
        context = json.loads(header)
        if not isinstance(context, dict):
            raise ValueError("the context must be a JSON object")
    except ValueError as exc:
        print(f"bad context: {exc}")
        return 1
    if not templates:
        print("no templates")
        return 1
    failed = 0
    for name, source in templates:
        print(f"--- {name.strip() or '(unnamed)'}")
        try:
            nodes, _ = Parser(tokenize(source)).block((), 1)
            result = "".join(render_all(nodes, ChainMap({}, context)))
        except TemplateError as exc:
            failed += 1
            print(f"error: {exc}")
        else:
            print(result.rstrip("\n"))
    print(f"--- rendered {len(templates) - failed} of {len(templates)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
