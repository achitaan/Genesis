"""The functions of formulas.

Each gets the evaluator and the trees of its arguments.
"""
from fractions import Fraction

from ..values import (DIV, NA, NAME, VALUE, CellError, compare, is_number,
                      number, round_number, truth)


def _numbers(evaluator, args):
    found = []
    for node in args:
        if node[0] != "ref":
            found.append(number(evaluator.evaluate(node)))
            continue
        for cell in node[1].occupied(evaluator.values):
            value = evaluator.cell(cell)
            if is_number(value):
                found.append(value)
    return found


def _sum(evaluator, args):
    return sum(_numbers(evaluator, args), Fraction(0))


def _count(evaluator, args):
    return Fraction(len(_numbers(evaluator, args)))


def _avg(evaluator, args):
    found = _numbers(evaluator, args)
    if not found:
        raise CellError(DIV)
    return sum(found, Fraction(0)) / len(found)


def _min(evaluator, args):
    return min(_numbers(evaluator, args), default=Fraction(0))


def _max(evaluator, args):
    return max(_numbers(evaluator, args), default=Fraction(0))


def _if(evaluator, args):
    chosen = args[1] if truth(evaluator.evaluate(args[0])) else args[2]
    return evaluator.evaluate(chosen)


def _truths(evaluator, args):
    return [truth(evaluator.evaluate(node)) for node in args]


def _and(evaluator, args):
    return all(_truths(evaluator, args))


def _or(evaluator, args):
    return any(_truths(evaluator, args))


def _not(evaluator, args):
    return not truth(evaluator.evaluate(args[0]))


def _abs(evaluator, args):
    return abs(number(evaluator.evaluate(args[0])))


def _round(evaluator, args):
    value = number(evaluator.evaluate(args[0]))
    places = number(evaluator.evaluate(args[1]))
    if places.denominator != 1 or not 0 <= places <= 6:
        raise CellError(VALUE)
    return round_number(value, int(places))


def _lookup(evaluator, args):
    key = evaluator.evaluate(args[0])
    if args[1][0] != "ref" or args[2][0] != "ref":
        raise CellError(VALUE)
    keys, results = args[1][1], args[2][1]
    if keys.size != results.size:
        raise CellError(VALUE)
    for position in range(keys.size):
        value = evaluator.values.get(keys.cell_at(position))
        if value is None or isinstance(value, CellError):
            continue
        # = never fails: values of different kinds are just unequal
        if compare("=", key, value):
            return evaluator.cell(results.cell_at(position))
    raise CellError(NA)


# name: (least and most arguments, function)
FUNCTIONS = {
    "SUM": (1, None, _sum), "COUNT": (1, None, _count),
    "AVG": (1, None, _avg), "MIN": (1, None, _min), "MAX": (1, None, _max),
    "IF": (3, 3, _if), "AND": (1, None, _and), "OR": (1, None, _or),
    "NOT": (1, 1, _not), "ABS": (1, 1, _abs), "ROUND": (2, 2, _round),
    "LOOKUP": (3, 3, _lookup),
}


def call(evaluator, name, args):
    if name not in FUNCTIONS:
        raise CellError(NAME)
    least, most, function = FUNCTIONS[name]
    if len(args) < least or (most is not None and len(args) > most):
        raise CellError(VALUE)
    return function(evaluator, args)
