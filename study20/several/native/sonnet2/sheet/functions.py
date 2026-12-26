"""The functions of formulas."""
from fractions import Fraction

from formula import nodes
from formula.nodes import Node
from operators import is_equal, is_numeric
from values import (BOOL, EMPTY, ERROR, NUMBER, Value, bool_value, error_value,
                    number_value, round_scaled)

AGGREGATES = ["SUM", "COUNT", "AVG", "MIN", "MAX"]
LOGICAL = ["AND", "OR"]


def argument_count_fits(name: str, count: int) -> bool:
    if name in AGGREGATES or name in LOGICAL:
        return count >= 1
    if name == "NOT" or name == "ABS":
        return count == 1
    if name == "ROUND":
        return count == 2
    return count == 3


def call_function(evaluator, node: Node) -> Value:
    name = node.name
    known = AGGREGATES + LOGICAL + ["IF", "NOT", "ABS", "ROUND", "LOOKUP"]
    if name not in known:
        return error_value("#NAME!")
    if not argument_count_fits(name, len(node.args)):
        return error_value("#VALUE!")
    if name in AGGREGATES:
        return aggregate(evaluator, name, node.args)
    if name in LOGICAL:
        return logical(evaluator, name, node.args)
    if name == "IF":
        return choose(evaluator, node.args)
    if name == "NOT":
        value = truth(evaluator, node.args[0])
        if value.kind == ERROR:
            return value
        return bool_value(not value.flag)
    if name == "ABS":
        value = numeric(evaluator, node.args[0])
        if value.kind == ERROR:
            return value
        return number_value(abs(value.number))
    if name == "ROUND":
        return rounded(evaluator, node.args)
    return lookup(evaluator, node.args)


def truth(evaluator, node: Node) -> Value:
    """The value of an argument that must be a truth value."""
    value = evaluator.evaluate(node)
    if value.kind == ERROR or value.kind == BOOL:
        return value
    return error_value("#VALUE!")


def numeric(evaluator, node: Node) -> Value:
    """The value of an argument that must be a number."""
    value = evaluator.evaluate(node)
    if value.kind == ERROR:
        return value
    if not is_numeric(value):
        return error_value("#VALUE!")
    return number_value(value.number)


def gather(evaluator, args: list[Node], numbers: list[Fraction]) -> Value:
    """Collects the numbers of the arguments; returns the first error or empty."""
    for arg in args:
        if arg.kind == nodes.REFERENCE:
            for key in arg.area.keys():
                value = evaluator.cell(key)
                if value.kind == ERROR:
                    return value
                if value.kind == NUMBER:
                    numbers.append(value.number)
        else:
            value = numeric(evaluator, arg)
            if value.kind == ERROR:
                return value
            numbers.append(value.number)
    return Value(EMPTY, Fraction(0), "", False)


def aggregate(evaluator, name: str, args: list[Node]) -> Value:
    numbers: list[Fraction] = []
    problem = gather(evaluator, args, numbers)
    if problem.kind == ERROR:
        return problem
    if name == "COUNT":
        return number_value(Fraction(len(numbers)))
    if name == "AVG" and len(numbers) == 0:
        return error_value("#DIV/0!")
    if len(numbers) == 0:
        return number_value(Fraction(0))
    result = numbers[0]
    for number in numbers[1:]:
        if name == "MIN":
            result = min(result, number)
        elif name == "MAX":
            result = max(result, number)
        else:
            result = result + number
    if name == "AVG":
        result = result / len(numbers)
    return number_value(result)


def logical(evaluator, name: str, args: list[Node]) -> Value:
    every = True
    some = False
    for arg in args:
        value = truth(evaluator, arg)
        if value.kind == ERROR:
            return value
        every = every and value.flag
        some = some or value.flag
    return bool_value(every if name == "AND" else some)


def choose(evaluator, args: list[Node]) -> Value:
    condition = truth(evaluator, args[0])
    if condition.kind == ERROR:
        return condition
    if condition.flag:
        return evaluator.evaluate(args[1])
    return evaluator.evaluate(args[2])


def rounded(evaluator, args: list[Node]) -> Value:
    value = numeric(evaluator, args[0])
    if value.kind == ERROR:
        return value
    places = numeric(evaluator, args[1])
    if places.kind == ERROR:
        return places
    if places.number.denominator != 1 or places.number < 0 or places.number > 6:
        return error_value("#VALUE!")
    decimals = int(places.number.numerator)
    return number_value(Fraction(round_scaled(value.number, decimals), 10 ** decimals))


def lookup(evaluator, args: list[Node]) -> Value:
    key = evaluator.evaluate(args[0])
    if key.kind == ERROR:
        return key
    if args[1].kind != nodes.REFERENCE or args[2].kind != nodes.REFERENCE:
        return error_value("#VALUE!")
    if args[1].area.size() != args[2].area.size():
        return error_value("#VALUE!")
    searched = args[1].area.keys()
    results = args[2].area.keys()
    for position in range(len(searched)):
        value = evaluator.cell(searched[position])
        if value.kind == EMPTY or value.kind == ERROR:
            continue
        if is_equal(key, value):
            return evaluator.cell(results[position])
    return error_value("#N/A!")
