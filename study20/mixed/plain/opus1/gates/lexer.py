"""Splits the lines of designs and scripts into tokens."""
import re

NUMBER, NAME, SYMBOL, END = "number", "name", "symbol", "end"

TOKEN = re.compile(r"""[ \t]*(?:
    (?P<number>(?:0x[0-9a-fA-F]+|0b[01]+|[0-9]+)(?![A-Za-z0-9_]))
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<symbol>==|!=|<=|>=|[-+=<>&|^~?:.,@'(){}\[\]])
  | (?P<end>$)
)""", re.VERBOSE)


class FormError(Exception):
    """A line does not have the form of a statement."""


def number_value(text):
    if text.startswith("0x"):
        return int(text, 16)
    if text.startswith("0b"):
        return int(text, 2)
    return int(text)


def statements(text):
    """Yield (line number, Tokens or None if the line cannot be split) for
    each line that is not blank and not only a comment."""
    for number, line in enumerate(text.split("\n"), 1):
        line = line.partition("#")[0]
        if not line.strip(" \t"):
            continue
        try:
            yield number, Tokens(line)
        except FormError:
            yield number, None


class Tokens:
    """The tokens of one line, taken from left to right."""

    def __init__(self, line):
        self.items = []
        self.next = 0
        position = 0
        while not self.items or self.items[-1][0] != END:
            match = TOKEN.match(line, position)
            if not match:
                raise FormError
            self.items.append((match.lastgroup, match[match.lastgroup]))
            position = match.end()

    def at_end(self):
        return self.items[self.next][0] == END

    def symbol(self):
        """The next token if it is a symbol, otherwise None."""
        kind, text = self.items[self.next]
        return text if kind == SYMBOL else None

    def at(self, kind):
        return self.items[self.next][0] == kind

    def skip(self):
        self.next += 1

    def accept(self, symbol):
        """Take the symbol if it comes next, and tell whether it did."""
        if self.symbol() != symbol:
            return False
        self.next += 1
        return True

    def expect(self, symbol):
        if not self.accept(symbol):
            raise FormError

    def expect_end(self):
        if not self.at_end():
            raise FormError

    def take(self, kind):
        if not self.at(kind):
            raise FormError
        self.next += 1
        return self.items[self.next - 1][1]

    def name(self):
        return self.take(NAME)

    def number(self):
        return number_value(self.take(NUMBER))
