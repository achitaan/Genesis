"""The values of cells and formulas."""

from fractions import Fraction

from cells.numbers import format_fixed, format_number

NUMBER = "number"
TEXT = "text"
TRUTH = "truth"
EMPTY = "empty"
ERROR = "error"

SYNTAX = "#SYNTAX!"
REF = "#REF!"
NAME = "#NAME!"
VALUE = "#VALUE!"
DIVISION = "#DIV/0!"
NOT_FOUND = "#N/A!"
CYCLE = "#CYCLE!"

ZERO = Fraction(0, 1)


class Value:
    """A number has its value in number; the text of all others is what is
    shown: TRUE or FALSE for a truth value, the code for an error."""

    def __init__(self, kind: str, number: Fraction, text: str) -> None:
        self.kind = kind
        self.number = number
        self.text = text

    def is_error(self) -> bool:
        return self.kind == ERROR

    def is_true(self) -> bool:
        return self.kind == TRUTH and self.text == "TRUE"

    def is_numeric(self) -> bool:
        """Whether it can be calculated with; empty counts as 0."""
        return self.kind == NUMBER or self.kind == EMPTY

    def as_text(self) -> str:
        """The value as it is shown without a decimals line."""
        if self.kind == NUMBER:
            return format_number(self.number)
        return self.text

    def shown(self, decimals: int | None) -> str:
        """The value as it is shown in a column with so many decimals."""
        if self.kind == NUMBER and decimals is not None:
            return format_fixed(self.number, decimals)
        return self.as_text()


def number_value(number: Fraction) -> Value:
    return Value(NUMBER, number, "")


def text_value(text: str) -> Value:
    return Value(TEXT, ZERO, text)


def truth_value(truth: bool) -> Value:
    return Value(TRUTH, ZERO, "TRUE" if truth else "FALSE")


def empty_value() -> Value:
    return Value(EMPTY, ZERO, "")


def error_value(code: str) -> Value:
    return Value(ERROR, ZERO, code)
