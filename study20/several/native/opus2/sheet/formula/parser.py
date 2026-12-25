"""Builds the tree of a formula from its text."""

from fractions import Fraction

from formula import lexer
from formula.lexer import FormulaSyntaxError, Token, tokenize
from formula.nodes import (
    Call,
    Chain,
    Formula,
    Literal,
    LostReference,
    Negation,
    Node,
    Reference,
)
from places import Area, area_between, parse_cell
from values import number_value, text_value, truth_value

COMPARISONS = ["=", "<>", "<", "<=", ">", ">="]

# From the loosest to the tightest binding.
OPERATOR_LEVELS = [COMPARISONS, ["&"], ["+", "-"], ["*", "/"]]


def parse_reference(text: str) -> Area:
    """The area of a reference token, whose `$` signs do not matter here."""
    corners = text.replace("$", "").split(":")
    return area_between(parse_cell(corners[0]), parse_cell(corners[-1]))


class Parser:
    def __init__(self, text: str) -> None:
        self.tokens = tokenize(text)
        self.position = 0
        self.areas: list[Area] = []

    def parse(self) -> Formula:
        root = self._expression(0)
        if self._current().kind != lexer.END:
            raise FormulaSyntaxError("something follows the expression")
        return Formula(root, self.areas)

    def _current(self) -> Token:
        return self.tokens[self.position]

    def _at_sign(self, sign: str) -> bool:
        token = self._current()
        return token.kind == lexer.SIGN and token.text == sign

    def _expect_sign(self, sign: str) -> None:
        if not self._at_sign(sign):
            raise FormulaSyntaxError(f"{sign} is missing")
        self.position += 1

    def _expression(self, level: int) -> Node:
        """An expression of operators of this level or tighter ones."""
        if level == len(OPERATOR_LEVELS):
            return self._signed()
        operators = OPERATOR_LEVELS[level]
        operands = [self._expression(level + 1)]
        found: list[str] = []
        while self._current().kind == lexer.SIGN and self._current().text in operators:
            if level == 0 and found:
                raise FormulaSyntaxError("more than one comparison")
            found.append(self._current().text)
            self.position += 1
            operands.append(self._expression(level + 1))
        if not found:
            return operands[0]
        return Chain(operands, found)

    def _signed(self) -> Node:
        count = 0
        while self._at_sign("-"):
            count += 1
            self.position += 1
        operand = self._primary()
        if count == 0:
            return operand
        return Negation(count, operand)

    def _primary(self) -> Node:
        token = self._current()
        if self._at_sign("("):
            self.position += 1
            inner = self._expression(0)
            self._expect_sign(")")
            return inner
        self.position += 1
        if token.kind == lexer.NUMBER:
            return Literal(number_value(Fraction(token.text)))
        if token.kind == lexer.TEXT:
            return Literal(text_value(token.text[1:-1].replace('""', '"')))
        if token.kind == lexer.REFERENCE:
            area = parse_reference(token.text)
            self.areas.append(area)
            return Reference(area)
        if token.kind == lexer.LOST_REFERENCE:
            return LostReference()
        if token.kind == lexer.WORD:
            return self._word(token.text)
        raise FormulaSyntaxError("an operand is missing")

    def _word(self, word: str) -> Node:
        """A function call or truth value; the word itself is already passed."""
        if self._at_sign("("):
            self.position += 1
            return Call(word, self._arguments())
        if word == "TRUE":
            return Literal(truth_value(True))
        if word == "FALSE":
            return Literal(truth_value(False))
        raise FormulaSyntaxError("unknown word")

    def _arguments(self) -> list[Node]:
        """The arguments after `(`, up to and including the `)`."""
        arguments: list[Node] = []
        if self._at_sign(")"):
            self.position += 1
            return arguments
        arguments.append(self._expression(0))
        while self._at_sign(","):
            self.position += 1
            arguments.append(self._expression(0))
        self._expect_sign(")")
        return arguments


def parse_formula(text: str) -> Formula:
    """Parses the text after the `=`; raises FormulaSyntaxError if it is wrong."""
    return Parser(text).parse()
