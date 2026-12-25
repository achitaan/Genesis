"""The values of cells and expressions.

A value is a Fraction, a str, a bool, EMPTY or an Error.
"""

from dataclasses import dataclass
from fractions import Fraction


class _Empty:
    def __repr__(self):
        return "EMPTY"


EMPTY = _Empty()


@dataclass(frozen=True)
class Error:
    code: str


SYNTAX = Error("#SYNTAX!")
VALUE = Error("#VALUE!")
BAD_REFERENCE = Error("#REF!")
DIVISION = Error("#DIV/0!")
NAME = Error("#NAME!")
NOT_FOUND = Error("#N/A!")
CYCLE = Error("#CYCLE!")


class FormulaError(Exception):
    """Raised while a formula is worked out; `error` becomes its value."""

    def __init__(self, error):
        super().__init__(error.code)
        self.error = error


def is_number(value):
    return isinstance(value, Fraction)


def as_number(value):
    """The number that `value` counts as."""
    if value is EMPTY:
        return Fraction(0)
    if not is_number(value):
        raise FormulaError(VALUE)
    return value


def as_truth(value):
    if not isinstance(value, bool):
        raise FormulaError(VALUE)
    return value
