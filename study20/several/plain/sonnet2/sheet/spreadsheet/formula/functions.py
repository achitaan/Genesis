"""The built-in functions. Each gets the evaluator and the unevaluated arguments."""
from fractions import Fraction
from typing import Callable, NamedTuple, Optional

from ..values import DIV0, NA, VALUE, ErrorValue, FormulaError, round_scaled
from . import nodes
from .operators import as_boolean, as_number, compare


class Function(NamedTuple):
    run: Callable
    minimum: int
    maximum: Optional[int]

    def accepts(self, count):
        return count >= self.minimum and (self.maximum is None or count <= self.maximum)


FUNCTIONS = {}


def function(name, minimum, maximum=None):
    def register(run):
        FUNCTIONS[name] = Function(run, minimum, maximum)
        return run
    return register


def collect_numbers(evaluator, arguments):
    numbers = []
    for argument in arguments:
        if isinstance(argument, nodes.Reference):
            for cell in evaluator.cells_in(argument.area):
                value = evaluator.read(cell)
                if isinstance(value, Fraction):
                    numbers.append(value)
        else:
            numbers.append(as_number(evaluator.evaluate(argument)))
    return numbers


def aggregate(name, combine):
    function(name, 1)(lambda evaluator, args: combine(collect_numbers(evaluator, args)))


def _average(numbers):
    if not numbers:
        raise FormulaError(DIV0)
    return sum(numbers, Fraction(0)) / len(numbers)


aggregate("SUM", lambda numbers: sum(numbers, Fraction(0)))
aggregate("COUNT", lambda numbers: Fraction(len(numbers)))
aggregate("AVG", _average)
aggregate("MIN", lambda numbers: min(numbers, default=Fraction(0)))
aggregate("MAX", lambda numbers: max(numbers, default=Fraction(0)))


@function("IF", 3, 3)
def _if(evaluator, args):
    condition = as_boolean(evaluator.evaluate(args[0]))
    return evaluator.evaluate(args[1] if condition else args[2])


def _booleans(evaluator, args):
    return [as_boolean(evaluator.evaluate(argument)) for argument in args]


@function("AND", 1)
def _and(evaluator, args):
    return all(_booleans(evaluator, args))


@function("OR", 1)
def _or(evaluator, args):
    return any(_booleans(evaluator, args))


@function("NOT", 1, 1)
def _not(evaluator, args):
    return not as_boolean(evaluator.evaluate(args[0]))


@function("ABS", 1, 1)
def _abs(evaluator, args):
    return abs(as_number(evaluator.evaluate(args[0])))


@function("ROUND", 2, 2)
def _round(evaluator, args):
    number = as_number(evaluator.evaluate(args[0]))
    places = as_number(evaluator.evaluate(args[1]))
    if places.denominator != 1 or not 0 <= places <= 6:
        raise FormulaError(VALUE)
    places = places.numerator
    return Fraction(round_scaled(number, places), 10 ** places)


@function("LOOKUP", 3, 3)
def _lookup(evaluator, args):
    key = evaluator.evaluate(args[0])
    searched, results = args[1], args[2]
    if not (isinstance(searched, nodes.Reference)
            and isinstance(results, nodes.Reference)
            and searched.area.size == results.area.size):
        raise FormulaError(VALUE)
    area = searched.area
    for cell in evaluator.cells_in(area):
        value = evaluator.cell_values[cell]
        if isinstance(value, ErrorValue):
            continue
        # Different kinds are unequal, so `=` never fails here.
        if compare("=", key, value):
            index = ((cell.row - area.top_left.row) * len(area.columns)
                     + cell.column - area.top_left.column)
            return evaluator.read(results.area.cell_at(index))
    raise FormulaError(NA)
