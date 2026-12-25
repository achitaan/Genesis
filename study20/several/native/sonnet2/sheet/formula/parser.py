"""Builds the syntax tree from the tokens."""
from fractions import Fraction

from address import Area, Cell, column_number
from formula import lexer
from formula.lexer import FormulaError, Token, tokenize
from formula.nodes import (Node, binary, broken_reference, call, constant,
                           negate, reference)
from values import bool_value, number_value, text_value

COMPARISONS = ["=", "<>", "<", "<=", ">", ">="]
MAX_DEPTH = 2000


def parse_number(text: str) -> Fraction:
    """The exact value of digits with an optional point and `-`."""
    parts = text.split(".")
    if len(parts) == 1:
        return Fraction(int(text))
    return Fraction(int(parts[0] + parts[1]), 10 ** len(parts[1]))


def parse_corner(text: str) -> Cell:
    plain = text.replace("$", "")
    return Cell(column_number(plain[0]), int(plain[1:]))


def parse_reference(text: str) -> Area:
    corners = text.split(":")
    return Area(parse_corner(corners[0]), parse_corner(corners[len(corners) - 1]))


class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.index = 0
        self.depth = 0

    def peek(self) -> Token:
        return self.tokens[self.index]

    def take(self) -> Token:
        token = self.tokens[self.index]
        if token.kind != lexer.END:
            self.index += 1
        return token

    def at_sign(self, sign: str) -> bool:
        token = self.peek()
        return token.kind == lexer.SIGN and token.text == sign

    def expect(self, sign: str) -> None:
        if not self.at_sign(sign):
            raise FormulaError("expected " + sign)
        self.take()

    def comparison(self) -> Node:
        left = self.joined()
        token = self.peek()
        if token.kind == lexer.SIGN and token.text in COMPARISONS:
            self.take()
            return binary(token.text, left, self.joined())
        return left

    def joined(self) -> Node:
        node = self.total()
        while self.at_sign("&"):
            self.take()
            node = binary("&", node, self.total())
        return node

    def total(self) -> Node:
        node = self.product()
        while self.at_sign("+") or self.at_sign("-"):
            operator = self.take().text
            node = binary(operator, node, self.product())
        return node

    def product(self) -> Node:
        node = self.signed()
        while self.at_sign("*") or self.at_sign("/"):
            operator = self.take().text
            node = binary(operator, node, self.signed())
        return node

    def signed(self) -> Node:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise FormulaError("nested too deeply")
        if self.at_sign("-"):
            self.take()
            node = negate(self.signed())
        else:
            node = self.primary()
        self.depth -= 1
        return node

    def primary(self) -> Node:
        token = self.take()
        if token.kind == lexer.NUMBER:
            return constant(number_value(parse_number(token.text)))
        if token.kind == lexer.STRING:
            return constant(text_value(token.text))
        if token.kind == lexer.REFERENCE:
            return reference(parse_reference(token.text))
        if token.kind == lexer.BROKEN:
            return broken_reference()
        if token.kind == lexer.WORD:
            return self.word(token.text)
        if token.kind == lexer.SIGN and token.text == "(":
            node = self.comparison()
            self.expect(")")
            return node
        raise FormulaError("unexpected " + token.text)

    def word(self, name: str) -> Node:
        if self.at_sign("("):
            self.take()
            return call(name, self.arguments())
        if name == "TRUE":
            return constant(bool_value(True))
        if name == "FALSE":
            return constant(bool_value(False))
        raise FormulaError("unknown word " + name)

    def arguments(self) -> list[Node]:
        args: list[Node] = []
        if self.at_sign(")"):
            self.take()
            return args
        args.append(self.comparison())
        while self.at_sign(","):
            self.take()
            args.append(self.comparison())
        self.expect(")")
        return args


def parse_formula(source: str) -> Node:
    """Parses the text after `=`; raises FormulaError if it is wrong."""
    parser = Parser(tokenize(source))
    node = parser.comparison()
    if parser.peek().kind != lexer.END:
        raise FormulaError("something left over")
    return node
