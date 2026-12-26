"""Reading formulas."""

from fractions import Fraction

from formula.lexer import END, NUMBER, REFERENCE, SIGN, TEXT, WORD, FormulaSyntaxError, Token, tokenize
from formula.nodes import Call, Constant, Formula, Negation, Operation, ReferenceNode
from formula.reference import Reference

COMPARISONS = ("=", "<>", "<", "<=", ">", ">=")
# Operators worked out from left to right, from the loosest to the tightest.
LEFT_TO_RIGHT = (("&",), ("+", "-"), ("*", "/"))


def is_formula(content):
    return content.startswith("=")


def parse_content(content):
    """The Formula of a content that starts with `=`, or None if it is wrong."""
    try:
        return _Parser(tokenize(content[1:])).formula()
    except FormulaSyntaxError:
        return None


class _Parser:
    def __init__(self, tokens):
        self._tokens = tokens + [Token(END, "")]
        self._position = 0
        self._areas = []

    def formula(self):
        expression = self._comparison()
        if self._next.kind != END:
            raise FormulaSyntaxError
        return Formula(expression, tuple(self._areas))

    @property
    def _next(self):
        return self._tokens[self._position]

    def _take(self):
        token = self._next
        self._position += 1
        return token

    def _take_sign(self, *signs):
        """The text of the next token if it is one of these signs, else None."""
        if self._next.kind == SIGN and self._next.text in signs:
            return self._take().text
        return None

    def _expect_sign(self, sign):
        if not self._take_sign(sign):
            raise FormulaSyntaxError

    def _comparison(self):
        left = self._operation(0)
        if sign := self._take_sign(*COMPARISONS):
            return Operation(sign, left, self._operation(0))
        return left

    def _operation(self, level):
        if level == len(LEFT_TO_RIGHT):
            return self._negation()
        left = self._operation(level + 1)
        while sign := self._take_sign(*LEFT_TO_RIGHT[level]):
            left = Operation(sign, left, self._operation(level + 1))
        return left

    def _negation(self):
        if self._take_sign("-"):
            return Negation(self._negation())
        return self._primary()

    def _primary(self):
        if self._take_sign("("):
            inner = self._comparison()
            self._expect_sign(")")
            return inner
        token = self._take()
        if token.kind == NUMBER:
            return Constant(Fraction(token.text))
        if token.kind == TEXT:
            return Constant(token.text[1:-1].replace('""', '"'))
        if token.kind == REFERENCE:
            return self._reference(token.text)
        if token.kind == WORD:
            if self._take_sign("("):
                return Call(token.text, self._arguments())
            if token.text in ("TRUE", "FALSE"):
                return Constant(token.text == "TRUE")
        raise FormulaSyntaxError

    def _reference(self, text):
        reference = Reference.parse(text)
        if not reference.is_lost:
            self._areas.append(reference.area)
        return ReferenceNode(reference)

    def _arguments(self):
        if self._take_sign(")"):
            return ()
        arguments = [self._comparison()]
        while self._take_sign(","):
            arguments.append(self._comparison())
        self._expect_sign(")")
        return tuple(arguments)
