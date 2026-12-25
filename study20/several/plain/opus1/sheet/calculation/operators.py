"""The operators, applied to values that are no errors."""

import operator
from fractions import Fraction

from calculation.values import DIVISION, VALUE, FormulaError, show, to_number


def _divide(a, b):
    if b == 0:
        raise FormulaError(DIVISION)
    return a / b


ARITHMETIC = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": _divide,
}

COMPARISONS = {
    "=": operator.eq,
    "<>": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


def apply(sign, a, b):
    if sign == "&":
        return show(a) + show(b)
    if sign in ARITHMETIC:
        return ARITHMETIC[sign](to_number(a), to_number(b))
    return compare(sign, a, b)


def compare(sign, a, b):
    a, b = _fill_empty(a, b), _fill_empty(b, a)
    if type(a) is type(b):
        return COMPARISONS[sign](a, b)
    if sign in ("=", "<>"):
        return sign == "<>"
    raise FormulaError(VALUE)


def _fill_empty(value, other):
    """What an empty value counts as beside the other one."""
    if value is not None:
        return value
    return "" if isinstance(other, str) else Fraction(0)
