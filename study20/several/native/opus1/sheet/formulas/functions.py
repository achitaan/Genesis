"""The functions that can be called in formulas."""

from fractions import Fraction

from cells.numbers import round_number
from formulas.expressions import Expression, Values, compare
from formulas.values import (
    DIVISION,
    EMPTY,
    NAME,
    NOT_FOUND,
    NUMBER,
    TRUTH,
    VALUE,
    ZERO,
    Value,
    error_value,
    number_value,
    truth_value,
)

ANY_NUMBER = -1
MOST_DECIMALS = 6
# The number of arguments; ANY_NUMBER means one or more.
ARGUMENT_COUNTS: dict[str, int] = {
    "SUM": ANY_NUMBER, "COUNT": ANY_NUMBER, "AVG": ANY_NUMBER, "MIN": ANY_NUMBER, "MAX": ANY_NUMBER,
    "AND": ANY_NUMBER, "OR": ANY_NUMBER, "NOT": 1,
    "IF": 3, "ABS": 1, "ROUND": 2, "LOOKUP": 3,
}


class Call(Expression):
    def __init__(self, name: str, arguments: list[Expression]) -> None:
        self.name = name
        self.arguments = arguments

    def evaluate(self, values: Values) -> Value:
        if self.name not in ARGUMENT_COUNTS:
            return error_value(NAME)
        count = ARGUMENT_COUNTS[self.name]
        if count == ANY_NUMBER and not self.arguments:
            return error_value(VALUE)
        if count != ANY_NUMBER and len(self.arguments) != count:
            return error_value(VALUE)
        if self.name == "IF":
            return choose(self.arguments, values)
        if self.name in ["AND", "OR", "NOT"]:
            return combine_truths(self.name, self.arguments, values)
        if self.name == "ABS":
            value = numeric_argument(self.arguments[0], values)
            return value if value.is_error() else number_value(abs(value.number))
        if self.name == "ROUND":
            return round_argument(self.arguments, values)
        if self.name == "LOOKUP":
            return look_up(self.arguments, values)
        return aggregate(self.name, self.arguments, values)


def truth_argument(argument: Expression, values: Values) -> Value:
    """The argument if it is a truth value, else an error."""
    value = argument.evaluate(values)
    if value.is_error() or value.kind == TRUTH:
        return value
    return error_value(VALUE)


def numeric_argument(argument: Expression, values: Values) -> Value:
    """The argument if it is a number or empty, else an error."""
    value = argument.evaluate(values)
    if value.is_error() or value.is_numeric():
        return value
    return error_value(VALUE)


def choose(arguments: list[Expression], values: Values) -> Value:
    condition = truth_argument(arguments[0], values)
    if condition.is_error():
        return condition
    return arguments[1 if condition.is_true() else 2].evaluate(values)


def combine_truths(name: str, arguments: list[Expression], values: Values) -> Value:
    """AND, OR and NOT; every argument is worked out."""
    trues = 0
    for argument in arguments:
        value = truth_argument(argument, values)
        if value.is_error():
            return value
        if value.is_true():
            trues += 1
    if name == "AND":
        return truth_value(trues == len(arguments))
    if name == "OR":
        return truth_value(trues > 0)
    return truth_value(trues == 0)


def round_argument(arguments: list[Expression], values: Values) -> Value:
    value = numeric_argument(arguments[0], values)
    if value.is_error():
        return value
    decimals = numeric_argument(arguments[1], values)
    if decimals.is_error():
        return decimals
    count = decimals.number
    if count.denominator != 1 or count < 0 or count > MOST_DECIMALS:
        return error_value(VALUE)
    return number_value(round_number(value.number, count.numerator))


def aggregate(name: str, arguments: list[Expression], values: Values) -> Value:
    """SUM, COUNT, AVG, MIN and MAX."""
    numbers: list[Fraction] = []
    for argument in arguments:
        area = argument.referred_area()
        if area is None:
            value = numeric_argument(argument, values)
            if value.is_error():
                return value
            numbers.append(value.number)
            continue
        for position in area.positions():
            value = values.get(position)
            if value.is_error():
                return value
            if value.kind == NUMBER:
                numbers.append(value.number)
    if name == "COUNT":
        return number_value(Fraction(len(numbers), 1))
    if not numbers:
        return error_value(DIVISION) if name == "AVG" else number_value(ZERO)
    if name == "MIN":
        return number_value(min(numbers))
    if name == "MAX":
        return number_value(max(numbers))
    total = ZERO
    for number in numbers:
        total += number
    if name == "AVG":
        return number_value(total / len(numbers))
    return number_value(total)


def look_up(arguments: list[Expression], values: Values) -> Value:
    key = arguments[0].evaluate(values)
    if key.is_error():
        return key
    searched = arguments[1].referred_area()
    results = arguments[2].referred_area()
    if searched is None or results is None or searched.size() != results.size():
        return error_value(VALUE)
    targets = results.positions()
    for number, position in enumerate(searched.positions()):
        value = values.get(position)
        if value.kind == EMPTY or value.is_error():
            continue
        if compare("=", key, value).is_true():
            return values.get(targets[number])
    return error_value(NOT_FOUND)
