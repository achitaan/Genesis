"""The functions of formulas.

A function gets the evaluator and its arguments as expressions, so that it decides itself
which of them are worked out and how.
"""

from dataclasses import dataclass
from fractions import Fraction
from typing import Callable

from formula.nodes import ReferenceNode
from formula.operators import equal
from formula.rounding import round_half_away
from formula.values import (
    DIVISION, EMPTY, NOT_FOUND, VALUE, Error, FormulaError, as_number, as_truth, is_number,
)

MAX_DECIMALS = 6


@dataclass(frozen=True)
class Function:
    run: Callable
    count: int | None  # number of arguments; None means one or more

    def accepts(self, count):
        return count >= 1 if self.count is None else count == self.count


def _numbers(evaluator, arguments):
    """The numbers that SUM and its relatives take together."""
    numbers = []
    for argument in arguments:
        if isinstance(argument, ReferenceNode):
            for value in evaluator.area_values(argument.reference):
                if isinstance(value, Error):
                    raise FormulaError(value)
                if is_number(value):
                    numbers.append(value)
        else:
            numbers.append(as_number(evaluator.evaluate(argument)))
    return numbers


def _over_numbers(calculate):
    return Function(lambda evaluator, arguments: calculate(_numbers(evaluator, arguments)), None)


def _average(numbers):
    if not numbers:
        raise FormulaError(DIVISION)
    return sum(numbers, Fraction(0)) / len(numbers)


def _over_truths(calculate, count=None):
    def run(evaluator, arguments):
        return calculate([as_truth(evaluator.evaluate(argument)) for argument in arguments])

    return Function(run, count)


def _if(evaluator, arguments):
    condition, chosen, otherwise = arguments
    return evaluator.evaluate(chosen if as_truth(evaluator.evaluate(condition)) else otherwise)


def _abs(evaluator, arguments):
    return abs(as_number(evaluator.evaluate(arguments[0])))


def _round(evaluator, arguments):
    number = as_number(evaluator.evaluate(arguments[0]))
    decimals = as_number(evaluator.evaluate(arguments[1]))
    if decimals.denominator != 1 or not 0 <= decimals <= MAX_DECIMALS:
        raise FormulaError(VALUE)
    return round_half_away(number, int(decimals))


def _lookup(evaluator, arguments):
    key = evaluator.evaluate(arguments[0])
    for argument in arguments[1:]:
        if not isinstance(argument, ReferenceNode) or argument.reference.is_lost:
            raise FormulaError(VALUE)
    searched, results = (argument.reference for argument in arguments[1:])
    if searched.area.size != results.area.size:
        raise FormulaError(VALUE)
    for value, cell in zip(evaluator.area_values(searched), results.area.cells()):
        if value is EMPTY or isinstance(value, Error) or not equal(key, value):
            continue
        result = evaluator.value_of(cell)
        if isinstance(result, Error):
            raise FormulaError(result)
        return result
    raise FormulaError(NOT_FOUND)


FUNCTIONS = {
    "SUM": _over_numbers(lambda numbers: sum(numbers, Fraction(0))),
    "COUNT": _over_numbers(lambda numbers: Fraction(len(numbers))),
    "AVG": _over_numbers(_average),
    "MIN": _over_numbers(lambda numbers: min(numbers, default=Fraction(0))),
    "MAX": _over_numbers(lambda numbers: max(numbers, default=Fraction(0))),
    "IF": Function(_if, 3),
    "AND": _over_truths(all),
    "OR": _over_truths(any),
    "NOT": _over_truths(lambda truths: not truths[0], 1),
    "ABS": Function(_abs, 1),
    "ROUND": Function(_round, 2),
    "LOOKUP": Function(_lookup, 3),
}
