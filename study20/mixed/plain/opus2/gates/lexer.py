"""Splits a line of a design or script into names, numbers and symbols."""

import re

TOKEN = re.compile(r"""
    [ \t]*
    (?: (?P<name>[A-Za-z_][A-Za-z0-9_]*)
      | (?P<number>0x[0-9A-Fa-f]+|0b[01]+|[0-9]+)(?![A-Za-z0-9_])
      | (?P<symbol>==|!=|<=|>=|[-=<>+&^|~?:(){}\[\],.'@])
    )""", re.VERBOSE)

NAME, NUMBER, SYMBOL, END = "name", "number", "symbol", "end of line"


class LineError(Exception):
    """The line does not have the form it should have."""


def tokenize(line):
    """Return the tokens of a line without its comment, as pairs (kind, value)."""
    line = line.split("#", 1)[0].rstrip(" \t")
    tokens = []
    position = 0
    while position < len(line):
        match = TOKEN.match(line, position)
        if not match:
            raise LineError
        kind = match.lastgroup
        text = match.group(kind)
        tokens.append((kind, to_number(text) if kind == NUMBER else text))
        position = match.end()
    return tokens


def to_number(text):
    base = {"0x": 16, "0b": 2}.get(text[:2])
    return int(text[2:], base) if base else int(text)


class TokenReader:
    """Reads the tokens of one line from left to right."""

    def __init__(self, tokens):
        self.tokens = tokens + [(END, None)]
        self.position = 0

    def at_end(self):
        return self.tokens[self.position][0] == END

    def next_is(self, kind):
        return self.tokens[self.position][0] == kind

    def _take(self, kind):
        found, value = self.tokens[self.position]
        if found != kind:
            raise LineError
        self.position += 1
        return value

    def name(self):
        return self._take(NAME)

    def number(self):
        return self._take(NUMBER)

    def accept(self, *symbols):
        """Take the next token if it is one of the symbols; return it or None."""
        kind, value = self.tokens[self.position]
        if kind == SYMBOL and value in symbols:
            self.position += 1
            return value
        return None

    def expect(self, symbol):
        if not self.accept(symbol):
            raise LineError

    def finish(self):
        if not self.at_end():
            raise LineError
