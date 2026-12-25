"""Conversions of values and the operators of formulas."""
from fractions import Fraction

from ..values import DIV0, VALUE, FormulaError, show


def as_number(value):
    if value is None:
        return Fraction(0)
    if isinstance(value, Fraction):
        return value
    raise FormulaError(VALUE)


def as_boolean(value):
    if isinstance(value, bool):
        return value
    raise FormulaError(VALUE)


def _divide(a, b):
    if b == 0:
        raise FormulaError(DIV0)
    return a / b


_ARITHMETIC = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "/": _divide,
}

_ORDER = {
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


def compare(sign, left, right):
    if left is None:
        left = "" if isinstance(right, str) else Fraction(0)
    if right is None:
        right = "" if isinstance(left, str) else Fraction(0)
    if type(left) is not type(right):
        if sign in ("=", "<>"):
            return sign == "<>"
        raise FormulaError(VALUE)
    if sign == "=":
        return left == right
    if sign == "<>":
        return left != right
    return _ORDER[sign](left, right)


def apply(sign, left, right):
    if sign in _ARITHMETIC:
        return _ARITHMETIC[sign](as_number(left), as_number(right))
    if sign == "&":
        return show(left) + show(right)
    return compare(sign, left, right)
