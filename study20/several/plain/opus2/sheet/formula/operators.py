"""The operators with two sides; both are values without errors."""

import operator
from fractions import Fraction

from formula.values import DIVISION, EMPTY, VALUE, FormulaError, as_number
from output.numbers import show_value


def _arithmetic(calculate):
    return lambda left, right: calculate(as_number(left), as_number(right))


def _divide(left, right):
    if right == 0:
        raise FormulaError(DIVISION)
    return left / right


def _join(left, right):
    return show_value(left) + show_value(right)


def _fill_empty(value, other):
    """What `value` counts as in a comparison with `other`."""
    if value is not EMPTY:
        return value
    return "" if isinstance(other, str) else Fraction(0)


def _comparison(compare, for_different_kinds=None):
    def run(left, right):
        first, second = _fill_empty(left, right), _fill_empty(right, left)
        if type(first) is type(second):
            return compare(first, second)
        if for_different_kinds is None:
            raise FormulaError(VALUE)
        return for_different_kinds

    return run


OPERATORS = {
    "+": _arithmetic(operator.add),
    "-": _arithmetic(operator.sub),
    "*": _arithmetic(operator.mul),
    "/": _arithmetic(_divide),
    "&": _join,
    "=": _comparison(operator.eq, for_different_kinds=False),
    "<>": _comparison(operator.ne, for_different_kinds=True),
    "<": _comparison(operator.lt),
    "<=": _comparison(operator.le),
    ">": _comparison(operator.gt),
    ">=": _comparison(operator.ge),
}


def equal(left, right):
    return OPERATORS["="](left, right)
