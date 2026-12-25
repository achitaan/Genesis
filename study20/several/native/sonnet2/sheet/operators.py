"""The operators of formulas; their operands are never errors."""
from fractions import Fraction

from values import (BOOL, EMPTY, ERROR, NUMBER, TEXT, Value, bool_value,
                    error_value, number_value, show, text_value)


def is_numeric(value: Value) -> bool:
    return value.kind == NUMBER or value.kind == EMPTY


def apply_negate(value: Value) -> Value:
    if value.kind == ERROR:
        return value
    if not is_numeric(value):
        return error_value("#VALUE!")
    return number_value(-value.number)


def beside(value: Value, other: Value) -> Value:
    """What an empty value counts as next to another one."""
    if value.kind != EMPTY:
        return value
    if other.kind == TEXT:
        return text_value("")
    return number_value(Fraction(0))


def is_equal(left: Value, right: Value) -> bool:
    first = beside(left, right)
    second = beside(right, left)
    if first.kind != second.kind:
        return False
    if first.kind == NUMBER:
        return first.number == second.number
    if first.kind == TEXT:
        return first.text == second.text
    return first.flag == second.flag


def order_of(first: Value, second: Value) -> int:
    """-1, 0 or 1 for two values of the same kind."""
    if first.kind == NUMBER:
        if first.number < second.number:
            return -1
        return 1 if first.number > second.number else 0
    if first.kind == TEXT:
        if first.text < second.text:
            return -1
        return 1 if first.text > second.text else 0
    return int(first.flag) - int(second.flag)


def compare(operator: str, left: Value, right: Value) -> Value:
    if operator == "=":
        return bool_value(is_equal(left, right))
    if operator == "<>":
        return bool_value(not is_equal(left, right))
    first = beside(left, right)
    second = beside(right, left)
    if first.kind != second.kind:
        return error_value("#VALUE!")
    order = order_of(first, second)
    if operator == "<":
        return bool_value(order < 0)
    if operator == "<=":
        return bool_value(order <= 0)
    if operator == ">":
        return bool_value(order > 0)
    return bool_value(order >= 0)


def arithmetic(operator: str, left: Value, right: Value) -> Value:
    if not is_numeric(left) or not is_numeric(right):
        return error_value("#VALUE!")
    if operator == "+":
        return number_value(left.number + right.number)
    if operator == "-":
        return number_value(left.number - right.number)
    if operator == "*":
        return number_value(left.number * right.number)
    if right.number == 0:
        return error_value("#DIV/0!")
    return number_value(left.number / right.number)


def apply_binary(operator: str, left: Value, right: Value) -> Value:
    if operator == "&":
        return text_value(show(left, -1) + show(right, -1))
    if operator in ["+", "-", "*", "/"]:
        return arithmetic(operator, left, right)
    return compare(operator, left, right)
