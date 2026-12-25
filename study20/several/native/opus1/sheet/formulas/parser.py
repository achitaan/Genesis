"""Reads formulas."""

from cells.numbers import parse_unsigned
from cells.positions import Area
from errors import FormulaError
from formulas.expressions import (
    COMPARISONS,
    BadReference,
    Expression,
    Literal,
    Negative,
    Operation,
    Reference,
)
from formulas.functions import Call
from formulas.tokens import (
    BAD_REFERENCE,
    END,
    NUMBER,
    REFERENCE,
    SIGN,
    TEXT,
    WORD,
    Token,
    parse_corner,
    split_tokens,
)
from formulas.values import number_value, text_value, truth_value

# The operators worked out from left to right, from the loosest to the tightest.
LEVELS = [["&"], ["+", "-"], ["*", "/"]]


class Formula:
    """An expression with all areas to which it refers."""

    def __init__(self, expression: Expression, areas: list[Area]) -> None:
        self.expression = expression
        self.areas = areas


def parse_formula(text: str) -> Formula:
    """Reads a content that starts with `=`; raises FormulaError."""
    parser = Parser(split_tokens(text))
    expression = parser.parse_comparison()
    if parser.current().kind != END:
        raise FormulaError()
    return Formula(expression, parser.areas)


def parse_reference(text: str) -> Area:
    corners = text.split(":")
    first = parse_corner(corners[0])
    last = parse_corner(corners[-1])
    if first is None or last is None:
        raise FormulaError()
    return Area(first, last)


class Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.position = 0
        self.areas: list[Area] = []

    def current(self) -> Token:
        return self.tokens[self.position]

    def take(self) -> Token:
        token = self.tokens[self.position]
        if token.kind == END:
            raise FormulaError()
        self.position += 1
        return token

    def expect(self, sign: str) -> None:
        if not self.take().is_sign(sign):
            raise FormulaError()

    def parse_comparison(self) -> Expression:
        left = self.parse_level(0)
        token = self.current()
        if token.kind == SIGN and token.text in COMPARISONS:
            self.take()
            return Operation(token.text, left, self.parse_level(0))
        return left

    def parse_level(self, level: int) -> Expression:
        if level == len(LEVELS):
            return self.parse_negative()
        result = self.parse_level(level + 1)
        while self.current().kind == SIGN and self.current().text in LEVELS[level]:
            operator = self.take().text
            result = Operation(operator, result, self.parse_level(level + 1))
        return result

    def parse_negative(self) -> Expression:
        if self.current().is_sign("-"):
            self.take()
            return Negative(self.parse_negative())
        return self.parse_primary()

    def parse_primary(self) -> Expression:
        token = self.take()
        if token.is_sign("("):
            result = self.parse_comparison()
            self.expect(")")
            return result
        if token.kind == NUMBER:
            number = parse_unsigned(token.text)
            if number is None:
                raise FormulaError()
            return Literal(number_value(number))
        if token.kind == TEXT:
            return Literal(text_value(token.text[1:-1].replace('""', '"')))
        if token.kind == BAD_REFERENCE:
            return BadReference()
        if token.kind == REFERENCE:
            area = parse_reference(token.text)
            self.areas.append(area)
            return Reference(area)
        if token.kind == WORD:
            return self.parse_word(token.text)
        raise FormulaError()

    def parse_word(self, word: str) -> Expression:
        if self.current().is_sign("("):
            self.take()
            return Call(word, self.parse_arguments())
        if word == "TRUE" or word == "FALSE":
            return Literal(truth_value(word == "TRUE"))
        raise FormulaError()

    def parse_arguments(self) -> list[Expression]:
        """The arguments of a function, up to its closing parenthesis."""
        arguments: list[Expression] = []
        if self.current().is_sign(")"):
            self.take()
            return arguments
        arguments.append(self.parse_comparison())
        while self.current().is_sign(","):
            self.take()
            arguments.append(self.parse_comparison())
        self.expect(")")
        return arguments
