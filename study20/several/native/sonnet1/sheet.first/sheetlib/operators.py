"""The operators of formulas, on values that are not errors."""
from sheetlib import values


def arithmetic(operator, left, right):
    allowed = [values.NUMBER, values.EMPTY]
    if left.kind not in allowed or right.kind not in allowed:
        return values.error_value("#VALUE!")
    if operator == "+":
        return values.number_value(left.number + right.number)
    if operator == "-":
        return values.number_value(left.number - right.number)
    if operator == "*":
        return values.number_value(left.number * right.number)
    if right.number == 0:
        return values.error_value("#DIV/0!")
    return values.number_value(left.number / right.number)


def join(left, right):
    return values.text_value(values.shown(left, -1) + values.shown(right, -1))


def filled(value, other):
    """What an empty value stands for beside `other`."""
    if value.kind != values.EMPTY:
        return value
    if other.kind == values.TEXT:
        return values.text_value("")
    return values.number_value(values.ZERO)


def compare(operator, left, right):
    first = filled(left, right)
    second = filled(right, left)
    if first.kind != second.kind:
        if operator == "=":
            return values.truth_value(False)
        if operator == "<>":
            return values.truth_value(True)
        return values.error_value("#VALUE!")
    less = False
    same = False
    if first.kind == values.TEXT:
        less = first.text < second.text
        same = first.text == second.text
    else:
        less = first.number < second.number
        same = first.number == second.number
    if operator == "=":
        truth = same
    elif operator == "<>":
        truth = not same
    elif operator == "<":
        truth = less
    elif operator == "<=":
        truth = less or same
    elif operator == ">":
        truth = not less and not same
    else:
        truth = not less
    return values.truth_value(truth)
