"""Tokens shared by design files and scripts."""

import re

TOKEN = re.compile(r"""
    [ \t]+
  | (?P<number>0x[0-9A-Fa-f]+|0b[01]+|[0-9]+)(?![A-Za-z0-9_])
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<symbol>==|!=|<=|>=|[<>=+\-&|^~?:()\[\]{},.'@])
""", re.VERBOSE)


class SyntaxFault(Exception):
    """A line that is not a statement as described."""


def split_lines(text):
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def tokenize(line):
    """Return a list of (kind, value) pairs; the comment is dropped."""
    line = line.split("#", 1)[0]
    tokens = []
    position = 0
    while position < len(line):
        match = TOKEN.match(line, position)
        if not match:
            raise SyntaxFault
        position = match.end()
        kind = match.lastgroup
        if kind is None:
            continue
        text = match.group(kind)
        if kind == "number":
            base = {"0x": 16, "0b": 2}.get(text[:2], 10)
            tokens.append((kind, int(text[2:] if base != 10 else text, base)))
        else:
            tokens.append((kind, text))
    return tokens


class Cursor:
    """Reads the tokens of one line from left to right."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    def at_end(self):
        return self.position >= len(self.tokens)

    def peek(self):
        return (None, None) if self.at_end() else self.tokens[self.position]

    def take(self, kind):
        found, value = self.peek()
        if found != kind:
            raise SyntaxFault
        self.position += 1
        return value

    def name(self):
        return self.take("name")

    def number(self):
        return self.take("number")

    def accept(self, symbol):
        if self.peek() == ("symbol", symbol):
            self.position += 1
            return True
        return False

    def expect(self, symbol):
        if not self.accept(symbol):
            raise SyntaxFault

    def finish(self):
        if not self.at_end():
            raise SyntaxFault
