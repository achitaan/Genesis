"""The functions of the formula language.

Each function gets the evaluator and its argument trees, because some of them
take areas and IF leaves one argument alone.
"""

from fractions import Fraction

from errors import DIVISION, MISSING, VALUE, CellError
from values import as_bool, as_number, compare, is_number, rounded


def _numbers(evaluator, arguments):
    found = []
    for argument in arguments:
        area = evaluator.area_of(argument)
        if area is None:
            found.append(as_number(evaluator.value_of(argument)))
        else:
            values = [evaluator.checked(cell) for cell in area.cells()]
            found += [value for value in values if is_number(value)]
    return found


def _sum(evaluator, arguments):
    return sum(_numbers(evaluator, arguments), Fraction(0))


def _count(evaluator, arguments):
    return Fraction(len(_numbers(evaluator, arguments)))


def _average(evaluator, arguments):
    numbers = _numbers(evaluator, arguments)
    if not numbers:
        raise CellError(DIVISION)
    return sum(numbers) / len(numbers)


def _min(evaluator, arguments):
    return min(_numbers(evaluator, arguments), default=Fraction(0))


def _max(evaluator, arguments):
    return max(_numbers(evaluator, arguments), default=Fraction(0))


def _if(evaluator, arguments):
    condition = as_bool(evaluator.value_of(arguments[0]))
    return evaluator.value_of(arguments[1 if condition else 2])


def _and(evaluator, arguments):
    return all([as_bool(evaluator.value_of(argument)) for argument in arguments])


def _or(evaluator, arguments):
    return any([as_bool(evaluator.value_of(argument)) for argument in arguments])


def _not(evaluator, arguments):
    return not as_bool(evaluator.value_of(arguments[0]))


def _abs(evaluator, arguments):
    return abs(as_number(evaluator.value_of(arguments[0])))


def _round(evaluator, arguments):
    number, digits = [as_number(evaluator.value_of(argument)) for argument in arguments]
    if digits not in range(7):
        raise CellError(VALUE)
    return rounded(number, int(digits))


def _lookup(evaluator, arguments):
    key = evaluator.value_of(arguments[0])
    areas = [evaluator.area_of(argument) for argument in arguments[1:]]
    if None in areas:
        raise CellError(VALUE)
    keys, results = [area.cells() for area in areas]
    if len(keys) != len(results):
        raise CellError(VALUE)
    for cell, result in zip(keys, results):
        value = evaluator.cell_value(cell)
        if value is None or isinstance(value, CellError):
            continue
        if compare("=", key, value):
            return evaluator.checked(result)
    raise CellError(MISSING)


# name: (function, fewest arguments, most arguments or None)
FUNCTIONS = {
    "SUM": (_sum, 1, None),
    "COUNT": (_count, 1, None),
    "AVG": (_average, 1, None),
    "MIN": (_min, 1, None),
    "MAX": (_max, 1, None),
    "IF": (_if, 3, 3),
    "AND": (_and, 1, None),
    "OR": (_or, 1, None),
    "NOT": (_not, 1, 1),
    "ABS": (_abs, 1, 1),
    "ROUND": (_round, 2, 2),
    "LOOKUP": (_lookup, 3, 3),
}
