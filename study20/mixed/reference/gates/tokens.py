"""Tokens and numbers shared by the design language and the test scripts."""
import re

SPACE = re.compile(r"[ \t]*")
NUMBER = re.compile(r"(0x[0-9a-fA-F]+|0b[01]+|[0-9]+)(?![0-9A-Za-z_])")
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
SYMBOL = re.compile(r"==|!=|<=|>=|[:@=(),.'{}\[\]?~&|^+<>-]")
MAX_WIDTH = 64


class Fault(Exception):
    """A line breaks a rule; the line is filled in by whoever knows it."""

    def __init__(self, line=None):
        super().__init__(line)
        self.line = line


def split_line(line):
    """The tokens of one line as (kind, value) pairs."""
    text = line.split("#", 1)[0].rstrip()
    tokens = []
    pos = SPACE.match(text).end()
    while pos < len(text):
        for kind, pattern in (("number", NUMBER), ("name", NAME), ("symbol", SYMBOL)):
            match = pattern.match(text, pos)
            if match:
                break
        else:
            raise Fault
        word = match.group()
        tokens.append((kind, parse_number(word) if kind == "number" else word))
        pos = SPACE.match(text, match.end()).end()
    return tokens


def parse_number(word):
    base = {"0x": 16, "0b": 2}.get(word[:2], 10)
    return int(word, base)


class Cursor:
    """Reads the tokens of one line from left to right."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def at_end(self):
        return self.pos == len(self.tokens)

    def peek(self):
        return ("end", None) if self.at_end() else self.tokens[self.pos]

    def accept(self, *symbols):
        """Take the next token if it is one of the symbols."""
        kind, value = self.peek()
        if kind == "symbol" and value in symbols:
            self.pos += 1
            return value
        return None

    def expect(self, symbol):
        if not self.accept(symbol):
            raise Fault

    def take(self, kind):
        found, value = self.peek()
        if found != kind:
            raise Fault
        self.pos += 1
        return value

    def name(self):
        return self.take("name")

    def number(self, low=0, high=None):
        value = self.take("number")
        if value < low or (high is not None and value > high):
            raise Fault
        return value

    def finish(self):
        if not self.at_end():
            raise Fault
