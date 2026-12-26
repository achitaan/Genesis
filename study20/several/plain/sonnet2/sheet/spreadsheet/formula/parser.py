"""Recursive descent parser for formulas."""
from fractions import Fraction

from ..refs import Area, parse_cell
from . import nodes
from .tokens import WrongFormula, tokenize

# From the loosest to the tightest binding.
_LEVELS = (("&",), ("+", "-"), ("*", "/"))
_COMPARISONS = ("=", "<>", "<", "<=", ">", ">=")


class Formula:
    """A correct formula: its tree and every reference written in it."""

    def __init__(self, tree, areas):
        self.tree = tree
        self.areas = areas


def parse(source):
    """Parse the text after `=`; None if the formula is wrong."""
    try:
        parser = _Parser(tokenize(source))
        tree = parser.comparison()
        if parser.peek() is not None:
            return None
    except (WrongFormula, RecursionError):
        return None
    return Formula(tree, parser.areas)


class _Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.areas = []

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return None

    def take(self):
        token = self.peek()
        if token is None:
            raise WrongFormula()
        self.position += 1
        return token

    def take_sign(self, *signs):
        token = self.peek()
        if token and token.kind == "sign" and token.text in signs:
            self.position += 1
            return token.text
        return None

    def expect(self, sign):
        if not self.take_sign(sign):
            raise WrongFormula()

    def comparison(self):
        left = self.level(0)
        sign = self.take_sign(*_COMPARISONS)
        if sign is None:
            return left
        return nodes.Chain(left, [(sign, self.level(0))])

    def level(self, depth):
        if depth == len(_LEVELS):
            return self.unary()
        first = self.level(depth + 1)
        rest = []
        while sign := self.take_sign(*_LEVELS[depth]):
            rest.append((sign, self.level(depth + 1)))
        return nodes.Chain(first, rest) if rest else first

    def unary(self):
        times = 0
        while self.take_sign("-"):
            times += 1
        operand = self.primary()
        return nodes.Negate(operand, times) if times else operand

    def primary(self):
        token = self.take()
        if token.kind == "number":
            return nodes.Literal(Fraction(token.text))
        if token.kind == "text":
            return nodes.Literal(token.text[1:-1].replace('""', '"'))
        if token.kind == "boolean":
            return nodes.Literal(token.text == "TRUE")
        if token.kind == "lost":
            return nodes.LostReference()
        if token.kind == "reference":
            corners = [parse_cell(part) for part in token.text.replace("$", "").split(":")]
            area = Area.spanning(corners[0], corners[-1])
            self.areas.append(area)
            return nodes.Reference(area)
        if token.kind == "function":
            return nodes.Call(token.text, self.arguments())
        if token.text == "(":
            inner = self.comparison()
            self.expect(")")
            return inner
        raise WrongFormula()

    def arguments(self):
        self.expect("(")
        if self.take_sign(")"):
            return []
        arguments = [self.comparison()]
        while self.take_sign(","):
            arguments.append(self.comparison())
        self.expect(")")
        return arguments
