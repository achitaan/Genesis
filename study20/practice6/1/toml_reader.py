"""Read a TOML document and print it as indented JSON.

A statement that is wrong is reported with its line and column and skipped,
so one run shows every mistake in the file. Dates and times become strings.
"""
import datetime as dt
import json
import math
import re
import string
import sys
from typing import Any, Callable, NoReturn

BARE = re.compile(r"[A-Za-z0-9_-]+")
INTEGER = re.compile(r"[+-]?(?:0|[1-9](?:_?\d)*)")
BASED = re.compile(r"0(?:x[\da-fA-F](?:_?[\da-fA-F])*|o[0-7](?:_?[0-7])*|b[01](?:_?[01])*)")
FLOAT = re.compile(r"[+-]?(?:0|[1-9](?:_?\d)*)(?:\.\d(?:_?\d)*)?(?:[eE][+-]?\d(?:_?\d)*)?")
SPECIAL = re.compile(r"[+-]?(?:inf|nan)")
DATETIME = re.compile(
    r"(\d{4}-\d\d-\d\d)(?:[Tt ](\d\d:\d\d:\d\d(?:\.\d+)?)([Zz]|[+-]\d\d:\d\d)?)?"
    r"|(\d\d:\d\d:\d\d(?:\.\d+)?)")
SCALAR = re.compile(r"\d{4}-\d\d-\d\d \d\d:[^\s,\]}#]*|[^\s,\]}#]+")
ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}

Table = dict[str, Any]


class TomlError(Exception):
    def __init__(self, message: str, position: int) -> None:
        super().__init__(message)
        self.position = position


class Scanner:
    """Reads keys and values from the text at a moving position."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0

    def fail(self, message: str, position: int | None = None) -> NoReturn:
        raise TomlError(message, self.pos if position is None else position)

    def peek(self) -> str:
        return self.text[self.pos:self.pos + 1]

    def accept(self, literal: str) -> bool:
        if self.text.startswith(literal, self.pos):
            self.pos += len(literal)
            return True
        return False

    def expect(self, literal: str) -> None:
        if not self.accept(literal):
            found = self.peek()
            shown = "end of line" if found in ("", "\n") else repr(found)
            self.fail(f"expected {literal!r} but found {shown}")

    def blanks(self) -> None:
        while self.peek() in (" ", "\t"):
            self.pos += 1

    def comment(self) -> None:
        if self.peek() == "#":
            end = self.text.find("\n", self.pos)
            self.pos = len(self.text) if end < 0 else end

    def whitespace(self) -> None:
        """Skip blanks, newlines and comments, as allowed inside arrays."""
        while self.peek() and self.peek() in " \t\n#":
            if self.peek() == "#":
                self.comment()
            else:
                self.pos += 1

    def end_of_statement(self) -> None:
        self.blanks()
        self.comment()
        if self.peek() not in ("", "\n"):
            self.fail(f"unexpected {self.peek()!r} after the statement")
        self.pos += 1

    def key(self) -> list[str]:
        parts: list[str] = []
        while True:
            self.blanks()
            if self.peek() == '"':
                parts.append(self.basic_string())
            elif self.peek() == "'":
                parts.append(self.literal_string())
            elif match := BARE.match(self.text, self.pos):
                parts.append(match[0])
                self.pos = match.end()
            else:
                self.fail("expected a key")
            self.blanks()
            if not self.accept("."):
                return parts

    def value(self) -> Any:
        readers: list[tuple[str, Callable[[], Any]]] = [
            ('"""', self.long_basic_string), ('"', self.basic_string),
            ("'''", self.long_literal_string), ("'", self.literal_string),
            ("[", self.array), ("{", self.inline_table),
        ]
        for opening, reader in readers:
            if self.text.startswith(opening, self.pos):
                return reader()
        return self.scalar()

    def scalar(self) -> Any:
        match = SCALAR.match(self.text, self.pos)
        if not match:
            self.fail("expected a value")
        word = match[0]
        result: Any
        if word in ("true", "false"):
            result = word == "true"
        elif INTEGER.fullmatch(word):
            result = int(word.replace("_", ""))
        elif BASED.fullmatch(word):
            result = int(word.replace("_", ""), 0)
        elif FLOAT.fullmatch(word) or SPECIAL.fullmatch(word):
            result = float(word.replace("_", ""))
        elif when := DATETIME.fullmatch(word):
            result = self.moment(word, when)
        else:
            self.fail(f"{word!r} is not a value; strings need quotes")
        self.pos = match.end()
        return result

    def moment(self, word: str, when: re.Match[str]) -> dt.date | dt.time:
        day, clock, _, alone = when.groups()
        try:
            if alone:
                return dt.time.fromisoformat(alone)
            if clock:
                return dt.datetime.fromisoformat(word.upper())
            return dt.date.fromisoformat(day)
        except ValueError as error:
            self.fail(f"bad date or time {word!r}: {error}")

    def basic_string(self) -> str:
        start = self.pos
        self.expect('"')
        pieces: list[str] = []
        while not self.accept('"'):
            char = self.peek()
            if char in ("", "\n"):
                self.fail("string is not closed", start)
            self.pos += 1
            pieces.append(self.escape() if char == "\\" else char)
        return "".join(pieces)

    def literal_string(self) -> str:
        start = self.pos
        self.expect("'")
        end = self.text.find("'", self.pos)
        if end < 0 or "\n" in self.text[self.pos:end]:
            self.fail("string is not closed", start)
        self.pos = end + 1
        return self.text[start + 1:end]

    def long_basic_string(self) -> str:
        start = self.pos
        self.expect('"""')
        self.accept("\n")
        pieces: list[str] = []
        while not self.accept('"""'):
            char = self.peek()
            if not char:
                self.fail("multi-line string is not closed", start)
            self.pos += 1
            if char != "\\":
                pieces.append(char)
            elif match := re.compile(r"[ \t]*\n\s*").match(self.text, self.pos):
                self.pos = match.end()
            else:
                pieces.append(self.escape())
        for _ in range(2):      # up to two quotes may touch the closing ones
            if self.accept('"'):
                pieces.append('"')
        return "".join(pieces)

    def long_literal_string(self) -> str:
        start = self.pos
        self.expect("'''")
        self.accept("\n")
        end = self.text.find("'''", self.pos)
        if end < 0:
            self.fail("multi-line string is not closed", start)
        body = self.text[self.pos:end]
        self.pos = end + 3
        return body

    def escape(self) -> str:
        letter = self.peek()
        self.pos += 1
        if letter in ESCAPES:
            return ESCAPES[letter]
        if letter in ("u", "U"):
            size = 4 if letter == "u" else 8
            digits = self.text[self.pos:self.pos + size]
            if len(digits) == size and set(digits) <= set(string.hexdigits):
                code = int(digits, 16)
                if code < 0xD800 or 0xE000 <= code <= 0x10FFFF:
                    self.pos += size
                    return chr(code)
            self.fail(f"bad character code \\{letter}{digits}", self.pos - 2)
        self.fail(f"unknown escape \\{letter}", self.pos - 2)

    def array(self) -> list[Any]:
        self.expect("[")
        items: list[Any] = []
        while True:
            self.whitespace()
            if self.accept("]"):
                return items
            if items:
                self.expect(",")
                self.whitespace()
                if self.accept("]"):
                    return items
            items.append(self.value())

    def inline_table(self) -> Table:
        self.expect("{")
        table: Table = {}
        self.blanks()
        if self.accept("}"):
            return table
        while True:
            start = self.pos
            path = self.key()
            self.expect("=")
            self.blanks()
            value = self.value()
            target = table
            for part in path[:-1]:
                target = target.setdefault(part, {})
                if not isinstance(target, dict):
                    self.fail(f"{part!r} already has a value", start)
            if path[-1] in target:
                self.fail(f"duplicate key {'.'.join(path)}", start)
            target[path[-1]] = value
            self.blanks()
            if self.accept("}"):
                return table
            self.expect(",")


class Document:
    """Applies statements to the tree and enforces the rules on redefinition."""

    def __init__(self, text: str) -> None:
        self.scanner = Scanner(text)
        self.root: Table = {}
        self.current: Table | None = self.root
        self.errors: list[str] = []
        self.headers: set[int] = set()     # ids of tables opened by [header]
        self.dotted: set[int] = set()      # ids of tables made by dotted keys
        self.sealed: set[int] = set()      # ids of inline tables and plain arrays

    def read(self) -> Table:
        scanner = self.scanner
        while scanner.pos < len(scanner.text):
            start = scanner.pos
            try:
                self.statement()
            except TomlError as error:
                self.report(error)
                end = scanner.text.find("\n", max(start, error.position))
                scanner.pos = len(scanner.text) if end < 0 else end + 1
        return self.root

    def report(self, error: TomlError) -> None:
        before = self.scanner.text[:error.position]
        line = before.count("\n") + 1
        column = error.position - (before.rfind("\n") + 1) + 1
        self.errors.append(f"line {line}, column {column}: {error}")

    def statement(self) -> None:
        scanner = self.scanner
        scanner.blanks()
        start = scanner.pos
        if scanner.peek() in ("", "\n", "#"):
            scanner.end_of_statement()
        elif scanner.accept("["):
            self.current = None     # keys after a bad header have no home
            double = scanner.accept("[")
            path = scanner.key()
            scanner.expect("]]" if double else "]")
            self.current = self.open_table(path, double, start)
            scanner.end_of_statement()
        else:
            path = scanner.key()
            scanner.expect("=")
            scanner.blanks()
            value = scanner.value()
            scanner.end_of_statement()
            if self.current is not None:
                self.assign(self.current, path, value, start)

    def descend(self, table: Table, part: str, start: int) -> Table:
        child = table.setdefault(part, {})
        if id(child) in self.sealed or not isinstance(child, (dict, list)):
            self.scanner.fail(f"{part!r} already has a value", start)
        return child[-1] if isinstance(child, list) else child

    def open_table(self, path: list[str], double: bool, start: int) -> Table:
        parent = self.root
        for part in path[:-1]:
            parent = self.descend(parent, part, start)
        name = path[-1]
        if double:
            tables = parent.setdefault(name, [])
            if not isinstance(tables, list) or id(tables) in self.sealed:
                self.scanner.fail(f"{name!r} is not an array of tables", start)
            tables.append({})
            return tables[-1]
        if isinstance(parent.get(name), list):
            self.scanner.fail(f"{name!r} is already an array", start)
        table = self.descend(parent, name, start)
        if id(table) in self.headers | self.dotted:
            self.scanner.fail(f"table [{'.'.join(path)}] is defined twice", start)
        self.headers.add(id(table))
        return table

    def assign(self, table: Table, path: list[str], value: Any, start: int) -> None:
        for part in path[:-1]:
            known = part in table
            table = self.descend(table, part, start)
            if not known:
                self.dotted.add(id(table))
            elif id(table) not in self.dotted:
                self.scanner.fail(f"cannot extend table {part!r} with a dotted key", start)
        if path[-1] in table:
            self.scanner.fail(f"duplicate key {'.'.join(path)}", start)
        table[path[-1]] = value
        if isinstance(value, (dict, list)):
            self.sealed.add(id(value))


def to_json(value: Any) -> Any:
    match value:
        case dict():
            return {key: to_json(item) for key, item in value.items()}
        case list():
            return [to_json(item) for item in value]
        case float() if not math.isfinite(value):
            return str(value)
        case dt.date() | dt.time():
            return value.isoformat()
    return value


def main() -> None:
    document = Document(sys.stdin.read().replace("\r\n", "\n"))
    root = document.read()
    print(json.dumps(to_json(root), indent=2, ensure_ascii=False))
    for error in document.errors:
        print(error)
    if document.errors:
        print(f"{len(document.errors)} statement(s) skipped")


if __name__ == "__main__":
    main()
