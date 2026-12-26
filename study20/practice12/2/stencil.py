"""A text template engine with filters, loops and inheritance.

The input is divided into sections by lines that start with ``@``
(anything before the first section is ignored):

    @data                    lines of ``dotted.path = VALUE`` (JSON or bare text)
    @template NAME           the lines up to the next section are the template
    @render NAME             render with the data known so far

Template syntax:

    {{ path.to.value | filter:arg | filter }}      {# comment #}
    {% if a and not b == 3 %} {% elif c %} {% else %} {% endif %}
    {% for item in list %} {% endfor %}            (with loop.index etc.)
    {% extends "name" %} {% block name %} {{ super }} {% endblock %}
A line holding nothing but one ``{% %}`` tag or comment leaves no blank line.
"""

from __future__ import annotations

import json
import operator
import re
import sys
from abc import ABC, abstractmethod
from collections import ChainMap
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import Any


class TemplateError(Exception):
    """A problem in a template, optionally with its position."""

    def __init__(self, message: str, where: str = "") -> None:
        super().__init__(message)
        self.where = where

    def __str__(self) -> str:
        return f"{self.where}: {self.args[0]}" if self.where else str(self.args[0])


FILTERS: dict[str, Callable[..., Any]] = {}


def template_filter(function: Callable[..., Any]) -> Callable[..., Any]:
    """Register a filter under its name and give its failures a good message."""

    def guarded(*args: Any) -> Any:
        try:
            return function(*args)
        except (TypeError, ValueError, AttributeError):
            shown = ", ".join(map(to_text, args[1:]))
            raise TemplateError(
                f"filter {function.__name__}({shown}) cannot handle {to_text(args[0])!r}") from None

    FILTERS[function.__name__] = guarded
    return guarded


def to_text(value: Any) -> str:
    match value:
        case None:
            return ""
        case bool():
            return "true" if value else "false"
        case list():
            return ", ".join(map(to_text, value))
    return str(value)


FILTERS["upper"] = lambda value: to_text(value).upper()
FILTERS["title"] = lambda value: to_text(value).title()
FILTERS["trim"] = lambda value: to_text(value).strip()


@template_filter
def default(value: Any, fallback: Any) -> Any:
    return fallback if value is None or value == "" else value


@template_filter
def length(value: Any) -> int:
    return len(value)


@template_filter
def sort(value: Any, key: str | None = None) -> list[Any]:
    return sorted(value, key=(lambda item: item.get(key, "")) if key else None)


@template_filter
def fixed(value: Any, digits: int = 2) -> str:
    return f"{value:,.{digits}f}"


class Expression:
    """Precedence from weakest: or, and, not, comparison, filter pipe, operand."""

    TOKEN = re.compile(r"""\s*("[^"]*"|'[^']*'|-?\d+(?:\.\d+)?|[A-Za-z_][\w.]*"""
                       r"""|[=!<>]=|[<>|:,])""")
    COMPARE: dict[str, Callable[[Any, Any], bool]] = {
        "==": operator.eq, "!=": operator.ne, "<": operator.lt, "<=": operator.le,
        ">": operator.gt, ">=": operator.ge, "in": lambda a, b: a in b,
    }
    LITERALS = {"true": True, "false": False, "none": None}

    def __init__(self, source: str) -> None:
        self.source = source.strip()
        self.tokens: list[str] = []
        position = 0
        while position < len(self.source):
            match = self.TOKEN.match(self.source, position)
            if match is None:
                raise TemplateError(f"cannot read expression '{self.source}'")
            self.tokens.append(match[1])
            position = match.end()
        self.index = 0
        self.evaluate = self._logic("or")
        if self._peek():
            raise TemplateError(f"unexpected '{self._peek()}' in '{self.source}'")

    def _peek(self) -> str:
        return self.tokens[self.index] if self.index < len(self.tokens) else ""

    def _accept(self, *expected: str) -> str:
        token = self._peek()
        if token and token in expected:
            self.index += 1
            return token
        return ""

    def _logic(self, word: str) -> Callable[[Context], Any]:
        """``or`` over ``and`` over ``not``; both words short-circuit."""
        deeper = (lambda: self._logic("and")) if word == "or" else self._negated
        terms = [deeper()]
        while self._accept(word):
            terms.append(deeper())
        if len(terms) == 1:
            return terms[0]
        combine = any if word == "or" else all
        return lambda context: combine(term(context) for term in terms)

    def _negated(self) -> Callable[[Context], Any]:
        if self._accept("not"):
            inner = self._negated()
            return lambda context: not inner(context)
        left = self._piped()
        if symbol := self._accept(*self.COMPARE):
            right, compare = self._piped(), self.COMPARE[symbol]

            def comparison(context: Context) -> bool:
                try:
                    return compare(left(context), right(context))
                except TypeError:
                    raise TemplateError(f"cannot compare in '{self.source}'") from None
            return comparison
        return left

    def _piped(self) -> Callable[[Context], Any]:
        value = self._operand()
        while self._accept("|"):
            name = self._peek()
            self.index += 1
            if name not in FILTERS:
                raise TemplateError(f"unknown filter '{name}'")
            arguments = []
            if self._accept(":"):
                arguments.append(self._operand())
                while self._accept(","):
                    arguments.append(self._operand())
            value = partial(self._run_filter, FILTERS[name], value, arguments)
        return value

    @staticmethod
    def _run_filter(function: Callable[..., Any], value: Callable[[Context], Any],
                    arguments: list[Callable[[Context], Any]], context: Context) -> Any:
        return function(value(context), *(argument(context) for argument in arguments))

    def _operand(self) -> Callable[[Context], Any]:
        token = self._peek()
        self.index += 1
        if token[:1] in ("'", '"') and token:
            return lambda context: token[1:-1]
        if re.match(r"-?\d", token):
            number = float(token) if "." in token else int(token)
            return lambda context: number
        if token in self.LITERALS:
            return lambda context: self.LITERALS[token]
        if re.match(r"[A-Za-z_]", token):
            return lambda context: context.lookup(token)
        raise TemplateError(f"value expected in '{self.source}'")


@dataclass
class Context:
    scope: ChainMap[str, Any]
    blocks: dict[str, list[Block]] = field(default_factory=dict)

    def lookup(self, path: str) -> Any:
        """Missing names give None, so that ``default`` can handle them."""
        value: Any = self.scope
        for part in path.split("."):
            if isinstance(value, list) and part.isdecimal():
                value = value[int(part)] if int(part) < len(value) else None
            else:
                value = value.get(part) if hasattr(value, "get") else None
        return value

    def child(self, **names: Any) -> Context:
        return Context(self.scope.new_child(names), self.blocks)


@dataclass
class Node(ABC):
    where: str

    @abstractmethod
    def render(self, context: Context) -> Iterator[str]: ...


type Body = Sequence[Node]


def render_body(body: Body, context: Context) -> Iterator[str]:
    for node in body:
        try:
            yield from node.render(context)
        except TemplateError as error:
            error.where = error.where or node.where
            raise


@dataclass
class Literal(Node):
    text: str

    def render(self, context: Context) -> Iterator[str]:
        yield self.text


@dataclass
class Output(Node):
    expression: Expression

    def render(self, context: Context) -> Iterator[str]:
        yield to_text(self.expression.evaluate(context))


@dataclass
class If(Node):
    branches: list[tuple[Expression | None, Body]]

    def render(self, context: Context) -> Iterator[str]:
        for condition, body in self.branches:
            if condition is None or condition.evaluate(context):
                yield from render_body(body, context)
                return


@dataclass
class For(Node):
    name: str
    items: Expression
    body: Body

    def render(self, context: Context) -> Iterator[str]:
        items = self.items.evaluate(context)
        if isinstance(items, dict):
            items = [{"key": key, "value": value} for key, value in items.items()]
        if not isinstance(items, list | None):
            raise TemplateError(f"cannot loop over '{self.items.source}'")
        for index, item in enumerate(items or [], start=1):
            loop = {"index": index, "first": index == 1, "last": index == len(items)}
            yield from render_body(self.body, context.child(**{self.name: item, "loop": loop}))


@dataclass
class Block(Node):
    name: str
    body: Body

    def render(self, context: Context) -> Iterator[str]:
        """Render the most derived version; ``super`` holds the next one."""
        versions = context.blocks.get(self.name, [self])
        text = ""
        for version in reversed(versions):
            text = "".join(render_body(version.body, context.child(super=text)))
        yield text


@dataclass
class Template:
    name: str
    body: list[Node] = field(default_factory=list)
    parent: str | None = None
    blocks: dict[str, Block] = field(default_factory=dict)


class TemplateParser:
    PIECE = re.compile(r"(^[ \t]*\{%(?:(?!%\})[^\n])*%\}[ \t]*\n|^[ \t]*\{#(?:(?!#\})[^\n])*#\}[ \t]*\n"
                       r"|\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\})", re.MULTILINE)

    def __init__(self, name: str, source: str) -> None:
        self.template = Template(name)
        self.pieces = self._split(source)
        self.where = name

    def _split(self, source: str) -> Iterator[tuple[str, str]]:
        """Yield (kind, content) and keep ``where`` at the current line."""
        line = 1
        for piece in self.PIECE.split(source):
            self.where = f"{self.template.name}:{line}"
            line += piece.count("\n")
            tag = piece.strip()
            if tag.startswith("{{") and tag.endswith("}}"):
                yield "output", tag[2:-2]
            elif tag.startswith("{%") and tag.endswith("%}"):
                yield "tag", tag[2:-2].strip()
            elif piece and not (tag.startswith("{#") and tag.endswith("#}")):
                yield "text", piece

    def parse(self) -> Template:
        try:
            self.template.body, _ = self._body()
        except TemplateError as error:
            error.where = error.where or self.where
            raise
        return self.template

    def _body(self, *closers: str) -> tuple[list[Node], str]:
        """Parse until one of ``closers``; return the nodes and that tag."""
        opened = self.where
        nodes: list[Node] = []
        for kind, content in self.pieces:
            if kind == "text":
                nodes.append(Literal(self.where, content))
            elif kind == "output":
                nodes.append(Output(self.where, Expression(content)))
            elif content.partition(" ")[0] in closers:
                return nodes, content
            elif node := self._tag(content):
                nodes.append(node)
        if closers:
            raise TemplateError(f"missing {closers[-1]}", opened)
        return nodes, ""

    def _tag(self, content: str) -> Node | None:
        where = self.where
        word, _, rest = content.partition(" ")
        if word == "if":
            return self._if(where, rest)
        if word == "for" and (match := re.fullmatch(r"(\w+) in (.+)", rest)):
            return For(where, match[1], Expression(match[2]), self._body("endfor")[0])
        if word == "extends" and (match := re.fullmatch(r'"([^"]+)"', rest.strip())):
            self.template.parent = match[1]
            return None
        if word == "block" and rest.isidentifier():
            if rest in self.template.blocks:
                raise TemplateError(f"block {rest} defined twice")
            block = Block(where, rest, self._body("endblock")[0])
            self.template.blocks[rest] = block
            return block
        raise TemplateError(f"cannot understand tag '{content}'")

    def _if(self, where: str, condition: str) -> If:
        branches: list[tuple[Expression | None, Body]] = []
        test: Expression | None = Expression(condition)
        while True:
            closers = ("elif", "else", "endif") if test else ("endif",)
            body, closer = self._body(*closers)
            branches.append((test, body))
            if closer == "endif":
                return If(where, branches)
            test = Expression(closer[4:]) if closer.startswith("elif") else None


class Library:
    def __init__(self) -> None:
        self.templates: dict[str, Template] = {}
        self.data: dict[str, Any] = {}

    def get(self, name: str) -> Template:
        if name not in self.templates:
            raise TemplateError(f"no template named {name}")
        return self.templates[name]

    def render(self, name: str) -> str:
        """Collect block versions from the template up to its root."""
        chain = [self.get(name)]
        while (parent := chain[-1].parent) is not None:
            if parent in (template.name for template in chain):
                raise TemplateError(f"{name} extends itself through {chain[-1].name}")
            chain.append(self.get(parent))
        context = Context(ChainMap({}, self.data))
        for template in chain:
            for block in template.blocks.values():
                context.blocks.setdefault(block.name, []).append(block)
        return "".join(render_body(chain[-1].body, context))

    def assign(self, line: str) -> None:
        path, equals, raw = map(str.strip, line.partition("="))
        if not equals or not path:
            raise TemplateError(f"data line needs 'path = value': {line.strip()}")
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            if raw[:1] in ("[", "{", '"'):
                raise TemplateError(f"invalid JSON for {path}") from None
            value = raw
        *parents, last = path.split(".")
        target = self.data
        for part in parents:
            target = target.setdefault(part, {})
            if not isinstance(target, dict):
                raise TemplateError(f"{path}: {part} is not a group")
        target[last] = value


def run_section(library: Library, header: str, body: list[str]) -> None:
    match header.split():
        case ["@data"]:
            for line in filter(str.strip, body):
                try:
                    library.assign(line)
                except TemplateError as error:
                    print(f"error: {error}")
        case ["@template", name]:
            source = "".join(f"{line}\n" for line in body)
            library.templates[name] = TemplateParser(name, source).parse()
        case ["@render", name]:
            print(f"--- {name} ---")
            print(library.render(name).rstrip("\n"))
        case _:
            raise TemplateError(f"unknown section '{header}'")


def main() -> None:
    library = Library()
    sections = re.split(r"^(@.*)\n?", sys.stdin.read(), flags=re.MULTILINE)
    for header, body in zip(sections[1::2], sections[2::2]):
        try:
            run_section(library, header, body.splitlines())
        except TemplateError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
