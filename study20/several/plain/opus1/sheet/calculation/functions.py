"""The functions of formulas.

Each gets the evaluator and the nodes of its arguments, which it works out
itself, and returns a value or raises FormulaError.
"""

from fractions import Fraction
from typing import NamedTuple

from calculation.operators import compare
from calculation.values import (
    DIVISION, NAME, NOT_FOUND, VALUE, ErrorValue, FormulaError, is_number,
    round_number, to_number, to_truth,
)
from formulas.nodes import Reference

MOST_DECIMALS = 6


def _numbers(evaluator, arguments):
    """The numbers of all arguments; in areas other values are skipped."""
    numbers = []
    for argument in arguments:
        if isinstance(argument, Reference):
            values = map(evaluator.cell_value, argument.area.cells())
            numbers += [value for value in values if is_number(value)]
        else:
            numbers.append(to_number(evaluator.evaluate(argument)))
    return numbers


def _sum(evaluator, *arguments):
    return sum(_numbers(evaluator, arguments), Fraction(0))


def _count(evaluator, *arguments):
    return Fraction(len(_numbers(evaluator, arguments)))


def _average(evaluator, *arguments):
    numbers = _numbers(evaluator, arguments)
    if not numbers:
        raise FormulaError(DIVISION)
    return sum(numbers) / len(numbers)


def _minimum(evaluator, *arguments):
    return min(_numbers(evaluator, arguments), default=Fraction(0))


def _maximum(evaluator, *arguments):
    return max(_numbers(evaluator, arguments), default=Fraction(0))


def _if(evaluator, condition, a, b):
    return evaluator.evaluate(a if to_truth(evaluator.evaluate(condition)) else b)


def _truths(evaluator, arguments):
    return [to_truth(evaluator.evaluate(argument)) for argument in arguments]


def _and(evaluator, *arguments):
    return all(_truths(evaluator, arguments))


def _or(evaluator, *arguments):
    return any(_truths(evaluator, arguments))


def _not(evaluator, argument):
    return not to_truth(evaluator.evaluate(argument))


def _absolute(evaluator, argument):
    return abs(to_number(evaluator.evaluate(argument)))


def _round(evaluator, argument, decimals):
    number = to_number(evaluator.evaluate(argument))
    count = to_number(evaluator.evaluate(decimals))
    if count.denominator != 1 or not 0 <= count <= MOST_DECIMALS:
        raise FormulaError(VALUE)
    return round_number(number, int(count))


def _lookup(evaluator, key, keys, results):
    wanted = evaluator.evaluate(key)
    if not isinstance(keys, Reference) or not isinstance(results, Reference):
        raise FormulaError(VALUE)
    if keys.area.size != results.area.size:
        raise FormulaError(VALUE)
    for cell, result in zip(keys.area.cells(), results.area.cells()):
        value = evaluator.stored_value(cell)
        if value is None or isinstance(value, ErrorValue):
            continue
        if compare("=", wanted, value):
            return evaluator.cell_value(result)
    raise FormulaError(NOT_FOUND)


class Function(NamedTuple):
    run: object
    least: int
    most: int | None  # None: no upper limit


FUNCTIONS = {
    "SUM": Function(_sum, 1, None),
    "COUNT": Function(_count, 1, None),
    "AVG": Function(_average, 1, None),
    "MIN": Function(_minimum, 1, None),
    "MAX": Function(_maximum, 1, None),
    "IF": Function(_if, 3, 3),
    "AND": Function(_and, 1, None),
    "OR": Function(_or, 1, None),
    "NOT": Function(_not, 1, 1),
    "ABS": Function(_absolute, 1, 1),
    "ROUND": Function(_round, 2, 2),
    "LOOKUP": Function(_lookup, 3, 3),
}


def call(evaluator, name, arguments):
    function = FUNCTIONS.get(name)
    if function is None:
        raise FormulaError(NAME)
    count = len(arguments)
    if count < function.least or function.most is not None and count > function.most:
        raise FormulaError(VALUE)
    return function.run(evaluator, *arguments)
