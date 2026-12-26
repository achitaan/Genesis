"""The functions of formulas."""
from fractions import Fraction

from sheetlib import operators
from sheetlib import values

AGGREGATES = ["SUM", "COUNT", "AVG", "MIN", "MAX"]
# The least and the most arguments (-1: no limit).
ARITY = {
    "SUM": (1, -1), "COUNT": (1, -1), "AVG": (1, -1), "MIN": (1, -1), "MAX": (1, -1),
    "IF": (3, 3), "AND": (1, -1), "OR": (1, -1), "NOT": (1, 1),
    "ABS": (1, 1), "ROUND": (2, 2), "LOOKUP": (3, 3),
}


class Collected:
    """The numbers of the arguments of an aggregate, or its first error."""

    def __init__(self):
        self.numbers = []
        self.error = None


def collect(evaluator, arguments):
    result = Collected()
    for argument in arguments:
        if argument.kind == "ref":
            for cell in evaluator.cells_in(argument.area):
                value = evaluator.value_of(cell)
                if value.kind == values.ERROR:
                    result.error = value
                    return result
                if value.kind == values.NUMBER:
                    result.numbers.append(value.number)
        else:
            value = as_number(evaluator.evaluate(argument))
            if value.kind == values.ERROR:
                result.error = value
                return result
            result.numbers.append(value.number)
    return result


def aggregate(evaluator, name, arguments):
    found = collect(evaluator, arguments)
    if found.error is not None:
        return found.error
    numbers = found.numbers
    if name == "COUNT":
        return values.number_value(Fraction(len(numbers)))
    if len(numbers) == 0:
        if name == "AVG":
            return values.error_value("#DIV/0!")
        return values.number_value(values.ZERO)
    if name == "MIN":
        return values.number_value(min(numbers))
    if name == "MAX":
        return values.number_value(max(numbers))
    total = values.ZERO
    for number in numbers:
        total += number
    if name == "AVG":
        total = total / len(numbers)
    return values.number_value(total)


def as_number(value):
    """A number, with empty as 0; errors stay; else #VALUE!."""
    if value.kind == values.NUMBER or value.kind == values.ERROR:
        return value
    if value.kind == values.EMPTY:
        return values.number_value(values.ZERO)
    return values.error_value("#VALUE!")


def as_truth(value):
    if value.kind == values.TRUTH or value.kind == values.ERROR:
        return value
    return values.error_value("#VALUE!")


def condition(evaluator, arguments):
    test = as_truth(evaluator.evaluate(arguments[0]))
    if test.kind == values.ERROR:
        return test
    chosen = arguments[1] if test.number == 1 else arguments[2]
    return evaluator.evaluate(chosen)


def logical(evaluator, name, arguments):
    results = []
    for argument in arguments:
        value = as_truth(evaluator.evaluate(argument))
        if value.kind == values.ERROR:
            return value
        results.append(value.number == 1)
    if name == "NOT":
        return values.truth_value(not results[0])
    if name == "AND":
        return values.truth_value(all(results))
    return values.truth_value(any(results))


def absolute(evaluator, arguments):
    value = as_number(evaluator.evaluate(arguments[0]))
    if value.kind == values.ERROR:
        return value
    return values.number_value(abs(value.number))


def round_off(evaluator, arguments):
    value = as_number(evaluator.evaluate(arguments[0]))
    if value.kind == values.ERROR:
        return value
    places = as_number(evaluator.evaluate(arguments[1]))
    if places.kind == values.ERROR:
        return places
    if places.number.denominator != 1 or places.number < 0 or places.number > 6:
        return values.error_value("#VALUE!")
    decimals = places.number.numerator
    units = values.rounded(value.number, decimals)
    return values.number_value(Fraction(units, 10 ** decimals))


def lookup(evaluator, arguments):
    key = evaluator.evaluate(arguments[0])
    if key.kind == values.ERROR:
        return key
    if arguments[1].kind != "ref" or arguments[2].kind != "ref":
        return values.error_value("#VALUE!")
    searched = arguments[1].area
    results = arguments[2].area
    if searched.size() != results.size():
        return values.error_value("#VALUE!")
    for cell in evaluator.cells_in(searched):
        value = evaluator.value_of(cell)
        if value.kind == values.ERROR or value.kind == values.EMPTY:
            continue
        found = operators.compare("=", key, value)
        if found.kind == values.TRUTH and found.number == 1:
            return evaluator.value_of(results.cell_at(searched.position(cell)))
    return values.error_value("#N/A!")


def call(evaluator, name, arguments):
    if name not in ARITY:
        return values.error_value("#NAME!")
    least, most = ARITY[name]
    if len(arguments) < least or (most != -1 and len(arguments) > most):
        return values.error_value("#VALUE!")
    if name in AGGREGATES:
        return aggregate(evaluator, name, arguments)
    if name == "IF":
        return condition(evaluator, arguments)
    if name == "ABS":
        return absolute(evaluator, arguments)
    if name == "ROUND":
        return round_off(evaluator, arguments)
    if name == "LOOKUP":
        return lookup(evaluator, arguments)
    return logical(evaluator, name, arguments)
