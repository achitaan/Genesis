"""What the operators do with values that are not errors."""

from fractions import Fraction

from values import (
    DIVISION_ERROR,
    EMPTY,
    NUMBER,
    TEXT,
    TRUTH,
    VALUE_ERROR,
    Value,
    number_value,
    show_value,
    text_value,
    truth_value,
)


class FormulaError(Exception):
    """Working out a formula ends with an error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def as_number(value: Value) -> Fraction:
    if value.kind == NUMBER:
        return value.number
    if value.kind == EMPTY:
        return Fraction(0)
    raise FormulaError(VALUE_ERROR)


def as_truth(value: Value) -> bool:
    if value.kind != TRUTH:
        raise FormulaError(VALUE_ERROR)
    return value.truth


def _fill_empty(value: Value, other: Value) -> Value:
    """What an empty side of a comparison counts as, beside the other side."""
    if value.kind != EMPTY:
        return value
    if other.kind == TEXT:
        return text_value("")
    return number_value(Fraction(0))


def _order(left: Value, right: Value) -> int:
    """-1, 0 or 1 for two values of the same kind."""
    if left.kind == NUMBER:
        return int(left.number > right.number) - int(left.number < right.number)
    if left.kind == TEXT:
        return int(left.text > right.text) - int(left.text < right.text)
    return int(left.truth) - int(right.truth)


def compare(left: Value, operator: str, right: Value) -> bool:
    left_side = _fill_empty(left, right)
    right_side = _fill_empty(right, left)
    if left_side.kind != right_side.kind:
        if operator == "=":
            return False
        if operator == "<>":
            return True
        raise FormulaError(VALUE_ERROR)
    order = _order(left_side, right_side)
    if operator == "=":
        return order == 0
    if operator == "<>":
        return order != 0
    if operator == "<":
        return order < 0
    if operator == "<=":
        return order <= 0
    if operator == ">":
        return order > 0
    return order >= 0


def _calculate(left: Fraction, operator: str, right: Fraction) -> Fraction:
    if operator == "+":
        return left + right
    if operator == "-":
        return left - right
    if operator == "*":
        return left * right
    if right == 0:
        raise FormulaError(DIVISION_ERROR)
    return left / right


def apply_operator(left: Value, operator: str, right: Value) -> Value:
    if operator == "&":
        return text_value(show_value(left) + show_value(right))
    if operator in ("+", "-", "*", "/"):
        return number_value(_calculate(as_number(left), operator, as_number(right)))
    return truth_value(compare(left, operator, right))
