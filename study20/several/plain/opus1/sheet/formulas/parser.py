"""Reads formulas."""

from fractions import Fraction

from addresses import Area
from formulas.lexer import FormulaSyntaxError, split_formula
from formulas.nodes import (
    BrokenReference, Call, Chain, Literal, Negation, Reference,
)

COMPARISONS = ("=", "<>", "<", "<=", ">", ">=")

# The operators that can be repeated, from the loosest to the tightest.
CHAINED = (("&",), ("+", "-"), ("*", "/"))

TRUTH_VALUES = {"TRUE": True, "FALSE": False}


def parse_formula(content):
    """Returns the node of a formula and the areas it refers to.

    content starts with `=`. Raises FormulaSyntaxError.
    """
    parser = _Parser(split_formula(content))
    node = parser.comparison()
    parser.expect_end()
    return node, parser.areas


class _Parser:
    def __init__(self, tokens):
        self._tokens = [token for token in tokens if token.kind != "space"]
        self._position = 0
        self.areas = []

    def _peek(self):
        """The text of the next token, or None after the last one."""
        if self._position == len(self._tokens):
            return None
        return self._tokens[self._position].text

    def _take(self):
        if self._position == len(self._tokens):
            raise FormulaSyntaxError("the formula ends too early")
        self._position += 1
        return self._tokens[self._position - 1]

    def _take_if(self, *signs):
        """Takes the next token if it is one of the signs; returns it or None."""
        return self._take().text if self._peek() in signs else None

    def _expect(self, sign):
        if not self._take_if(sign):
            raise FormulaSyntaxError(f"{sign!r} expected")

    def expect_end(self):
        if self._peek() is not None:
            raise FormulaSyntaxError(f"{self._peek()!r} is too much")

    def comparison(self):
        left = self._chain(0)
        sign = self._take_if(*COMPARISONS)
        return Chain(left, [(sign, self._chain(0))]) if sign else left

    def _chain(self, level):
        if level == len(CHAINED):
            return self._negation()
        first = self._chain(level + 1)
        rest = []
        while sign := self._take_if(*CHAINED[level]):
            rest.append((sign, self._chain(level + 1)))
        return Chain(first, rest) if rest else first

    def _negation(self):
        if self._take_if("-"):
            return Negation(self._negation())
        return self._primary()

    def _primary(self):
        kind, text = self._take()
        if kind == "number":
            return Literal(Fraction(text))
        if kind == "text":
            return Literal(text[1:-1].replace('""', '"'))
        if kind == "reference":
            area = Area.parse(text.replace("$", ""))
            self.areas.append(area)
            return Reference(area)
        if kind == "broken":
            return BrokenReference()
        if kind == "word":
            return self._word(text)
        if text == "(":
            node = self.comparison()
            self._expect(")")
            return node
        raise FormulaSyntaxError(f"{text!r} is not expected")

    def _word(self, word):
        if self._take_if("("):
            return Call(word, self._arguments())
        if word in TRUTH_VALUES:
            return Literal(TRUTH_VALUES[word])
        raise FormulaSyntaxError(f"{word!r} is not a function")

    def _arguments(self):
        if self._take_if(")"):
            return []
        arguments = [self.comparison()]
        while self._take_if(","):
            arguments.append(self.comparison())
        self._expect(")")
        return arguments
