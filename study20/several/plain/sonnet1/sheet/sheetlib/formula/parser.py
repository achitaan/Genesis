"""Turning a formula into a tree.

Nodes are tuples:
    ("value", v)            a number, text or truth value
    ("ref", Area)
    ("referr",)
    ("call", name, [node...])
    ("neg", count, node)
    ("chain", node, [(sign, node)...])    worked out from left to right
"""
from fractions import Fraction

from ..refs import parse_area
from .lexer import WrongFormula, tokens

_LEVELS = (("=", "<>", "<", "<=", ">", ">="), ("&",), ("+", "-"), ("*", "/"))
_MAX_DEPTH = 500


class _Parser:
    def __init__(self, items):
        self.items = items
        self.position = 0
        self.depth = 0

    def sign(self):
        """The sign that comes next, or None."""
        if self.position < len(self.items):
            token = self.items[self.position]
            if token.kind == "sign":
                return token.text
        return None

    def accept(self, sign):
        if self.sign() == sign:
            self.position += 1
            return True
        return False

    def expect(self, sign):
        if not self.accept(sign):
            raise WrongFormula

    def expression(self, level=0):
        if level == len(_LEVELS):
            return self.unary()
        first = self.expression(level + 1)
        rest = []
        while self.sign() in _LEVELS[level]:
            sign = self.sign()
            self.position += 1
            rest.append((sign, self.expression(level + 1)))
            if level == 0:  # at most one comparison
                break
        return ("chain", first, rest) if rest else first

    def unary(self):
        count = 0
        while self.accept("-"):
            count += 1
        node = self.primary()
        return ("neg", count, node) if count else node

    def primary(self):
        if self.accept("("):
            return self.bracketed()
        if self.position >= len(self.items):
            raise WrongFormula
        token = self.items[self.position]
        self.position += 1
        if token.kind == "number":
            return "value", Fraction(token.text)
        if token.kind == "string":
            return "value", token.text[1:-1].replace('""', '"')
        if token.kind == "ref":
            return "ref", parse_area(token.text.replace("$", ""))
        if token.kind == "referr":
            return ("referr",)
        if token.kind == "word":
            if self.accept("("):
                return "call", token.text, self.arguments()
            if token.text in ("TRUE", "FALSE"):
                return "value", token.text == "TRUE"
        raise WrongFormula

    def deeper(self):
        self.depth += 1
        if self.depth > _MAX_DEPTH:
            raise WrongFormula

    def bracketed(self):
        self.deeper()
        node = self.expression()
        self.expect(")")
        self.depth -= 1
        return node

    def arguments(self):
        if self.accept(")"):
            return []
        self.deeper()
        result = [self.expression()]
        while self.accept(","):
            result.append(self.expression())
        self.expect(")")
        self.depth -= 1
        return result


def parse(formula):
    parser = _Parser(tokens(formula))
    node = parser.expression()
    if parser.position != len(parser.items):
        raise WrongFormula
    return node


def references(node):
    """All areas written in a tree."""
    pending = [node]
    while pending:
        node = pending.pop()
        if node[0] == "ref":
            yield node[1]
        elif node[0] == "call":
            pending.extend(node[2])
        elif node[0] == "neg":
            pending.append(node[2])
        elif node[0] == "chain":
            pending.append(node[1])
            pending.extend(operand for _, operand in node[2])
