"""strata: parse, resolve and pretty print layered configuration files.

Standard input holds a bundle of virtual files, each introduced by a line
`=== name`.  Files whose names start with "main" are roots; every root is
resolved and printed in canonical form, with the origin of each value.

The format:

    include "base.conf"          # merge another file at this point
    include? "local.conf"        # the same, but a missing file is fine
    server {                     # section; repeated sections merge
        port = 8080              # define; an error if already defined here
        port := 9090             # override; an error if not defined yet
        hosts += ["c"]           # append to a list
        timeout = 5m             # durations: ms s m h d
        url = "http://${server.host}:${server.port}/"
    }
    server.tls.enabled = true    # dotted paths address nested sections
"""

from __future__ import annotations

import re
import sys
from collections import namedtuple
from textwrap import indent

Position = namedtuple("Position", "file line")
Token = namedtuple("Token", "kind text line")
Entry = namedtuple("Entry", "value origin")
Duration = namedtuple("Duration", "millis")
Reference = namedtuple("Reference", "path")

# Statements produced by the parser.
Include = namedtuple("Include", "name optional pos")
Assign = namedtuple("Assign", "path operator value pos")
Section = namedtuple("Section", "path body pos")

UNITS = {"d": 86_400_000, "h": 3_600_000, "m": 60_000, "s": 1000, "ms": 1}
KEYWORDS = {"true": True, "false": False, "none": None}


class ConfigError(Exception):
    def __init__(self, message: str, pos: Position | None = None):
        super().__init__(message)
        self.message = message
        self.pos = pos

    def __str__(self) -> str:
        if self.pos is None:
            return self.message
        return f"{self.pos.file}:{self.pos.line}: {self.message}"


class Lexer:
    RULES = [
        ("skip", r"[ \t\r]+|#[^\n]*"),
        ("newline", r"\n"),
        ("string", r'"(?:\\.|[^"\\\n])*"'),
        ("duration", r"\d+(?:ms|[smhd])\b"),
        ("float", r"-?\d+\.\d+"),
        ("int", r"-?\d+"),
        ("op", r":=|\+=|[=?{}\[\],.]"),
        ("ref", r"\$\{[^}\n]*\}"),
        ("name", r"[A-Za-z_][\w-]*"),
        ("error", r"."),
    ]
    PATTERN = re.compile("|".join(f"(?P<{kind}>{regex})" for kind, regex in RULES))

    @classmethod
    def tokens(cls, file: str, text: str):
        line = 1
        for match in cls.PATTERN.finditer(text):
            kind = match.lastgroup
            if kind == "error":
                raise ConfigError(f"unexpected character {match.group()!r}", Position(file, line))
            if kind != "skip":
                yield Token(kind, match.group(), line)
            if kind == "newline":
                line += 1
        yield Token("newline", "\n", line)
        yield Token("end", "", line)


class Parser:
    """Recursive descent parser for a single file."""

    def __init__(self, file: str, text: str):
        self.file = file
        self.tokens = list(Lexer.tokens(file, text))
        self.index = 0

    @property
    def current(self) -> Token:
        return self.tokens[self.index]

    def fail(self, wanted: str):
        found = {"newline": "end of line", "end": "end of file"}.get(
            self.current.kind, repr(self.current.text)
        )
        raise ConfigError(f"expected {wanted}, found {found}", self.position())

    def position(self) -> Position:
        return Position(self.file, self.current.line)

    def advance(self) -> Token:
        token = self.current
        self.index += 1
        return token

    def accept(self, text: str) -> bool:
        if self.current.kind in ("op", "name") and self.current.text == text:
            self.index += 1
            return True
        return False

    def expect(self, kind: str, wanted: str) -> str:
        if self.current.kind != kind:
            self.fail(wanted)
        return self.advance().text

    def skip_newlines(self) -> None:
        while self.current.kind == "newline":
            self.index += 1

    def parse(self) -> list:
        body = self.block()
        if self.current.kind != "end":
            self.fail("a statement")
        return body

    def block(self) -> list:
        statements = []
        while True:
            self.skip_newlines()
            if self.current.kind != "name":
                return statements
            statements.append(self.statement())
            if self.current.text != "}":
                self.expect("newline", "end of line")

    def statement(self):
        pos = self.position()
        following = self.tokens[self.index + 1]
        if self.current.text == "include" and (following.kind == "string" or following.text == "?"):
            self.advance()
            optional = self.accept("?")
            name = self.expect("string", "a quoted file name")
            return Include(name[1:-1], optional, pos)
        path = self.path()
        if self.accept("{"):
            body = self.block()
            if not self.accept("}"):
                self.fail(f"'}}' to close section {'.'.join(path)}")
            return Section(path, body, pos)
        for operator in ("=", ":=", "+="):
            if self.accept(operator):
                return Assign(path, operator, self.value(), pos)
        self.fail("'=', ':=', '+=' or '{'")

    def path(self) -> tuple[str, ...]:
        parts = [self.expect("name", "a key")]
        while self.accept("."):
            parts.append(self.expect("name", "a key after '.'"))
        return tuple(parts)

    def value(self):
        token = self.current
        if self.accept("["):
            return self.items()
        if token.kind == "name" and token.text in KEYWORDS:
            self.advance()
            return KEYWORDS[token.text]
        converters = {
            "string": lambda text: re.sub(r"\\(.)", r"\1", text[1:-1]),
            "int": int,
            "float": float,
            "duration": parse_duration,
            "ref": lambda text: Reference(text[2:-1].strip()),
        }
        if token.kind not in converters:
            self.fail("a value")
        return converters[token.kind](self.advance().text)

    def items(self) -> list:
        values = []
        self.skip_newlines()
        while not self.accept("]"):
            values.append(self.value())
            self.skip_newlines()
            if not self.accept(","):
                self.skip_newlines()
                if not self.accept("]"):
                    self.fail("',' or ']'")
                break
            self.skip_newlines()
        return values


def parse_duration(text: str) -> Duration:
    number, unit = re.fullmatch(r"(\d+)(\w+)", text).groups()
    return Duration(int(number) * UNITS[unit])


class Loader:
    """Evaluates statements from a bundle of files into one nested dict."""

    def __init__(self, bundle: dict[str, str]):
        self.bundle = bundle
        self.active: list[str] = []
        self.loaded: list[str] = []

    def load(self, name: str) -> dict:
        root: dict = {}
        self.include(name, root, None)
        return root

    def include(self, name: str, target: dict, pos: Position | None) -> None:
        if name in self.active:
            chain = " -> ".join([*self.active, name])
            raise ConfigError(f"include cycle: {chain}", pos)
        if name not in self.bundle:
            raise ConfigError(f"no such file: {name}", pos)
        self.active.append(name)
        self.loaded.append(name)
        self.apply(Parser(name, self.bundle[name]).parse(), target)
        self.active.pop()

    def apply(self, statements: list, scope: dict) -> None:
        for statement in statements:
            match statement:
                case Include(name, optional, pos):
                    if not optional or name in self.bundle:
                        self.include(name, scope, pos)
                case Section(path, body, pos):
                    self.apply(body, self.descend(scope, path, pos))
                case Assign((*parents, key), operator, value, pos):
                    parent = self.descend(scope, parents, pos)
                    parent[key] = self.combine(parent.get(key), key, operator, value, pos)

    @staticmethod
    def descend(scope: dict, path, pos: Position) -> dict:
        for key in path:
            scope = scope.setdefault(key, {})
            if not isinstance(scope, dict):
                raise ConfigError(f"{key} is a value, not a section", pos)
        return scope

    @staticmethod
    def combine(old, key: str, operator: str, value, pos: Position) -> Entry:
        if isinstance(old, dict):
            raise ConfigError(f"{key} is a section, not a value", pos)
        if operator == "=" and old is not None:
            first = f"{old.origin.file}:{old.origin.line}"
            raise ConfigError(f"{key} already defined at {first} (use := to override)", pos)
        if operator == ":=" and old is None:
            raise ConfigError(f"nothing to override: {key} is not defined", pos)
        if operator == "+=":
            if not isinstance(value, list):
                raise ConfigError("+= needs a list on the right", pos)
            if old is not None and not isinstance(old.value, list):
                raise ConfigError(f"cannot append to {key}: not a list", pos)
            value = (old.value if old else []) + value
        return Entry(value, pos)


class Resolver:
    """Substitutes ${path} references, in strings and as whole values."""

    PLACEHOLDER = re.compile(r"\$\{([^}]*)\}")

    def __init__(self, root: dict):
        self.root = root
        self.visiting: list[str] = []

    def lookup(self, path: str, pos: Position):
        node = self.root
        for key in path.split("."):
            if not isinstance(node, dict) or key not in node:
                raise ConfigError(f"unresolved reference ${{{path}}}", pos)
            node = node[key]
        if isinstance(node, dict):
            raise ConfigError(f"${{{path}}} refers to a section", pos)
        if path in self.visiting:
            raise ConfigError(f"reference cycle: {' -> '.join([*self.visiting, path])}", pos)
        self.visiting.append(path)
        value = self.resolve(node.value, node.origin)
        self.visiting.pop()
        return value

    def resolve(self, value, pos: Position):
        if isinstance(value, Reference):
            return self.lookup(value.path, pos)
        if isinstance(value, list):
            return [self.resolve(item, pos) for item in value]
        if isinstance(value, str):
            return self.PLACEHOLDER.sub(lambda m: self.as_text(self.lookup(m[1], pos)), value)
        return value

    @staticmethod
    def as_text(value) -> str:
        return value if isinstance(value, str) else format_value(value)

    def tree(self, node: dict, prefix: str = "") -> dict:
        result = {}
        for key, child in node.items():
            if isinstance(child, dict):
                result[key] = self.tree(child, f"{prefix}{key}.")
            else:
                self.visiting = [prefix + key]
                result[key] = Entry(self.resolve(child.value, child.origin), child.origin)
        return result


def format_value(value) -> str:
    match value:
        case None:
            return "none"
        case bool():
            return str(value).lower()
        case Duration(millis):
            unit = next(u for u, size in UNITS.items() if millis % size == 0 and (millis or u == "ms"))
            return f"{millis // UNITS[unit]}{unit}"
        case str():
            return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
        case list():
            return "[" + ", ".join(map(format_value, value)) + "]"
        case _:
            return str(value)


def format_tree(tree: dict) -> str:
    """Canonical text: values first, then sections, both sorted by key."""
    lines = []
    values = sorted((k, e) for k, e in tree.items() if not isinstance(e, dict))
    width = max((len(key) for key, _ in values), default=0)
    for key, entry in values:
        text = f"{key:<{width}} = {format_value(entry.value)}"
        lines.append(f"{text:<40}  # {entry.origin.file}:{entry.origin.line}")
    for key in sorted(k for k, e in tree.items() if isinstance(e, dict)):
        body = indent(format_tree(tree[key]), "    ")
        lines.append(f"{key} {{\n{body}\n}}" if body else f"{key} {{ }}")
    return "\n".join(lines)


def split_bundle(text: str) -> dict[str, str]:
    preamble, *pieces = re.split(r"^===[ \t]*(\S+)[ \t]*\n", text, flags=re.MULTILINE)
    if preamble.strip():
        raise ConfigError("input must start with a '=== name' line")
    return dict(zip(pieces[::2], pieces[1::2]))


def main() -> int:
    try:
        bundle = split_bundle(sys.stdin.read())
    except ConfigError as error:
        print(f"error: {error}")
        return 1
    roots = [name for name in bundle if name.startswith("main")]
    failed = 0
    for name in roots:
        loader = Loader(bundle)
        print(f"=== {name}")
        try:
            root = loader.load(name)
            tree = Resolver(root).tree(root)
        except ConfigError as error:
            failed += 1
            print(f"error: {error}\n")
            continue
        print(f"# files: {', '.join(loader.loaded)}")
        print(format_tree(tree), end="\n\n")
    print(f"{failed} of {len(roots)} roots failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
