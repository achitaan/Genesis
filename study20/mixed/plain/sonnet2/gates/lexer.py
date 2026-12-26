"""Splits the lines of designs and scripts into tokens.

A token is a tuple (kind, value) with kind "name", "number" or "symbol".
"""
import re

TOKEN = re.compile(
    r"[ \t]+|(?P<word>[A-Za-z0-9_]+)"
    r"|(?P<symbol>==|!=|<=|>=|[<>=@:.\[\]{}(),~+\-&^|?'])")
NUMBER = re.compile(r"0x[0-9A-Fa-f]+|0b[01]+|[0-9]+")


class BadLine(Exception):
    """A line that is not a statement as described."""


def lines(text):
    """Yield (line number, content without comment) of non-empty lines."""
    for number, line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        content = line.split("#", 1)[0]
        if content.strip(" \t"):
            yield number, content


def tokenize(content):
    tokens = []
    position = 0
    while position < len(content):
        match = TOKEN.match(content, position)
        if not match:
            raise BadLine
        position = match.end()
        word, symbol = match.group("word"), match.group("symbol")
        if symbol:
            tokens.append(("symbol", symbol))
        elif word:
            if word[0].isdigit():
                if not NUMBER.fullmatch(word):
                    raise BadLine
                base = {"0x": 16, "0b": 2}.get(word[:2], 10)
                digits = word if base == 10 else word[2:]
                tokens.append(("number", int(digits, base)))
            else:
                tokens.append(("name", word))
    return tokens


class Stream:
    """Reads the tokens of one line from left to right."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    def at_end(self):
        return self.position >= len(self.tokens)

    def accept(self, symbol):
        if (not self.at_end()
                and self.tokens[self.position] == ("symbol", symbol)):
            self.position += 1
            return True
        return False

    def expect(self, symbol):
        if not self.accept(symbol):
            raise BadLine

    def take(self, kind):
        if self.at_end() or self.tokens[self.position][0] != kind:
            raise BadLine
        self.position += 1
        return self.tokens[self.position - 1][1]

    def name(self):
        return self.take("name")

    def number(self):
        return self.take("number")

    def end(self):
        if not self.at_end():
            raise BadLine
