"""Pretty printer for a small Lisp-like notation.

The input mixes directives (lines starting with ':') with source text. Source
accumulates until a ':format', ':flat', ':stats' or ':check' directive, or the
end of input, at which point every form collected so far is processed.

    :width N        target line width (20-200)
    :indent N       body indent for special forms (1-8)
    :style NAME     'align' (arguments under the first) or 'block'
    :special NAME K treat NAME like 'define' with K distinguished arguments
    :format         pretty print the pending source
    :flat           print each pending form on one line
    :stats          report size and depth of the pending forms
    :check          only report whether the pending source parses
    :reset          discard pending source

Source syntax: lists in () or [], strings, numbers, symbols, ; comments,
and the quoting prefixes ' ` , and ,@ .
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field

TOKEN = re.compile(
    r"""
    (?P<space>\s+)
  | (?P<comment>;[^\n]*)
  | (?P<open>[(\[])
  | (?P<close>[)\]])
  | (?P<quote>,@|['`,])
  | (?P<string>"(?:\\.|[^"\\])*")
  | (?P<badstring>"(?:\\.|[^"\\])*)
  | (?P<atom>[^\s()\[\]'`,";]+)
    """,
    re.VERBOSE,
)
NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)")
PAIRS = {"(": ")", "[": "]"}


class ParseError(Exception):
    def __init__(self, line: int, message: str) -> None:
        super().__init__(f"line {line}: {message}")


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    line: int


@dataclass
class Atom:
    text: str
    prefix: str = ""

    def flat(self) -> str:
        return self.prefix + self.text


@dataclass
class Comment:
    text: str

    def flat(self) -> str:
        return ""


@dataclass
class Form:
    opener: str
    items: list[Node] = field(default_factory=list)
    prefix: str = ""

    @property
    def closer(self) -> str:
        return PAIRS[self.opener]

    def flat(self) -> str:
        inner = " ".join(item.flat() for item in self.items if not isinstance(item, Comment))
        return f"{self.prefix}{self.opener}{inner}{self.closer}"

    def has_comment(self) -> bool:
        return any(
            isinstance(item, Comment) or (isinstance(item, Form) and item.has_comment())
            for item in self.items
        )


Node = Atom | Comment | Form


def tokenize(lines: list[tuple[int, str]]) -> Iterator[Token]:
    for number, line in lines:
        for found in TOKEN.finditer(line):
            kind = found.lastgroup
            if kind == "badstring":
                raise ParseError(number, "unterminated string")
            if kind != "space":
                yield Token(kind, found.group(), number)


def parse(lines: list[tuple[int, str]]) -> list[Node]:
    root: list[Node] = []
    stack: list[tuple[Form, Token]] = []
    prefix = ""
    last_line = 0
    for token in tokenize(lines):
        target = stack[-1][0].items if stack else root
        last_line = token.line
        match token.kind:
            case "comment":
                target.append(Comment(token.text.rstrip()))
            case "quote":
                prefix += token.text
            case "open":
                form = Form(token.text, prefix=prefix)
                prefix = ""
                target.append(form)
                stack.append((form, token))
            case "close":
                if prefix:
                    raise ParseError(token.line, f"nothing to quote after {prefix}")
                if not stack:
                    raise ParseError(token.line, f"unexpected '{token.text}'")
                form, opening = stack.pop()
                if token.text != form.closer:
                    raise ParseError(
                        token.line,
                        f"'{token.text}' does not close '{opening.text}' from line {opening.line}",
                    )
            case _:
                target.append(Atom(token.text, prefix))
                prefix = ""
    if stack:
        raise ParseError(stack[-1][1].line, f"'{stack[-1][1].text}' is never closed")
    if prefix:
        raise ParseError(last_line, f"nothing to quote after {prefix}")
    return root


@dataclass
class Options:
    width: int = 60
    indent: int = 2
    style: str = "align"
    specials: dict[str, int] = field(
        default_factory=lambda: {
            "define": 1, "defun": 2, "lambda": 1, "let": 1,
            "when": 1, "unless": 1, "cond": 0, "begin": 0,
        }
    )


class Printer:
    def __init__(self, options: Options) -> None:
        self.options = options

    def render(self, node: Node, column: int = 0) -> list[str]:
        """Lay out a node; the first line starts at `column`, later ones are absolute."""
        if isinstance(node, Comment):
            return [node.text]
        if isinstance(node, Atom):
            return [node.flat()]
        if not node.has_comment():
            flat = node.flat()
            if column + len(flat) <= self.options.width:
                return [flat]
        return self.break_form(node, column)

    def break_form(self, form: Form, column: int) -> list[str]:
        start = column + len(form.prefix) + 1
        head = form.items[0] if form.items else None
        lines = [form.prefix + form.opener]
        rest = form.items
        indent = start

        if isinstance(head, Atom) and not NUMBER.fullmatch(head.text):
            lines[0] += head.flat()
            rest = form.items[1:]
            distinguished = self.options.specials.get(head.text)
            if distinguished is not None:
                indent = column + len(form.prefix) + self.options.indent
                rest = self.attach(lines, rest, column, distinguished)
            elif self.options.style == "align" and rest and not isinstance(rest[0], Comment):
                indent = start + len(head.flat()) + 1
                rest = self.attach(lines, rest, column, 1)
            else:
                indent = column + len(form.prefix) + self.options.indent
        elif rest and not isinstance(rest[0], Comment):
            first = self.render(rest[0], start)
            lines[0] += first[0]
            lines.extend(first[1:])
            rest = rest[1:]

        for item in rest:
            rendered = self.render(item, indent)
            lines.append(" " * indent + rendered[0])
            lines.extend(rendered[1:])

        # A trailing comment would swallow the closing bracket.
        if form.items and isinstance(form.items[-1], Comment):
            lines.append(" " * (start - 1) + form.closer)
        else:
            lines[-1] += form.closer
        return lines

    def attach(
        self, lines: list[str], items: list[Node], column: int, count: int
    ) -> list[Node]:
        """Put up to `count` items on the head line and return the remainder."""
        taken = 0
        while taken < min(count, len(items)) and not isinstance(items[taken], Comment):
            # Only the first line is relative to `column`; the rest are absolute.
            offset = len(lines[-1]) + 1 + (column if len(lines) == 1 else 0)
            rendered = self.render(items[taken], offset)
            lines[-1] += " " + rendered[0]
            lines.extend(rendered[1:])
            taken += 1
        return items[taken:]


def walk(node: Node, depth: int = 0) -> Iterator[tuple[Node, int]]:
    yield node, depth
    if isinstance(node, Form):
        for child in node.items:
            yield from walk(child, depth + 1)


def statistics(forms: list[Node]) -> list[str]:
    counts: Counter[str] = Counter()
    heads: Counter[str] = Counter()
    deepest = 0
    for form in forms:
        for node, depth in walk(form):
            match node:
                case Form(items=[Atom(text=name), *_]):
                    counts["lists"] += 1
                    heads[name] += 1
                    deepest = max(deepest, depth + 1)
                case Form():
                    counts["lists"] += 1
                    deepest = max(deepest, depth + 1)
                case Atom(text=text) if text.startswith('"'):
                    counts["strings"] += 1
                case Atom(text=text) if NUMBER.fullmatch(text):
                    counts["numbers"] += 1
                case Atom():
                    counts["symbols"] += 1
                case Comment():
                    counts["comments"] += 1
    kinds = ("lists", "symbols", "numbers", "strings", "comments")
    report = [", ".join(f"{kind}={counts[kind]}" for kind in kinds), f"max depth={deepest}"]
    if heads:
        common = sorted(heads.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        report.append("top heads: " + ", ".join(f"{name} x{n}" for name, n in common))
    return report


class DirectiveError(Exception):
    pass


class Session:
    def __init__(self) -> None:
        self.options = Options()
        self.pending: list[tuple[int, str]] = []

    def feed(self, number: int, line: str) -> None:
        if not line.startswith(":"):
            self.pending.append((number, line))
            return
        name, *args = line[1:].split() or [""]
        try:
            self.directive(name, args)
        except DirectiveError as exc:
            print(f"line {number}: {exc}")

    def directive(self, name: str, args: list[str]) -> None:
        match name, args:
            case "width", [value]:
                self.options.width = self.bounded(value, 20, 200)
            case "indent", [value]:
                self.options.indent = self.bounded(value, 1, 8)
            case "style", ["align" | "block" as style]:
                self.options.style = style
            case "special", [symbol, count]:
                self.options.specials[symbol] = self.bounded(count, 0, 5)
            case ("format" | "flat" | "stats" | "check"), []:
                self.process(name)
            case "reset", []:
                print(f"discarded {len(self.pending)} line(s)")
                self.pending.clear()
            case _:
                raise DirectiveError(f"bad directive ':{' '.join([name, *args])}'")

    @staticmethod
    def bounded(text: str, low: int, high: int) -> int:
        if not text.isdigit() or not low <= int(text) <= high:
            raise DirectiveError(f"expected a number from {low} to {high}, got '{text}'")
        return int(text)

    def process(self, mode: str) -> None:
        source, self.pending = self.pending, []
        try:
            forms = parse(source)
        except ParseError as exc:
            print(f"syntax error, {exc}")
            return
        if mode == "check":
            print(f"ok: {sum(not isinstance(f, Comment) for f in forms)} form(s)")
        elif mode == "stats":
            print("\n".join(statistics(forms)))
        elif mode == "flat":
            for form in forms:
                if not isinstance(form, Comment):
                    print(form.flat())
        else:
            printer = Printer(self.options)
            for form in forms:
                print("\n".join(printer.render(form)))


def main() -> None:
    session = Session()
    for number, line in enumerate(sys.stdin.read().splitlines(), start=1):
        session.feed(number, line)
    if any(line.strip() for _, line in session.pending):
        session.process("format")


if __name__ == "__main__":
    main()
