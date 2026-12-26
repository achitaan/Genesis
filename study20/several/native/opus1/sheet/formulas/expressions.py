"""The expressions of formulas and how they are worked out."""

from cells.positions import Area, Position
from formulas.values import (
    DIVISION,
    EMPTY,
    NUMBER,
    REF,
    TEXT,
    VALUE,
    ZERO,
    Value,
    empty_value,
    error_value,
    number_value,
    text_value,
    truth_value,
)

COMPARISONS = ["=", "<>", "<", "<=", ">", ">="]


class Values:
    """The values of the cells that are worked out already."""

    def __init__(self) -> None:
        self.known: dict[Position, Value] = {}

    def get(self, position: Position) -> Value:
        if position in self.known:
            return self.known[position]
        return empty_value()


class Expression:
    def evaluate(self, values: Values) -> Value:
        raise NotImplementedError

    def referred_area(self) -> Area | None:
        """The area if the expression is just a reference, else None."""
        return None


class Literal(Expression):
    def __init__(self, value: Value) -> None:
        self.value = value

    def evaluate(self, values: Values) -> Value:
        return self.value


class BadReference(Expression):
    """`#REF!` in a formula."""

    def evaluate(self, values: Values) -> Value:
        return error_value(REF)


class Reference(Expression):
    def __init__(self, area: Area) -> None:
        self.area = area

    def evaluate(self, values: Values) -> Value:
        if self.area.size() > 1:
            return error_value(VALUE)
        return values.get((self.area.top, self.area.left))

    def referred_area(self) -> Area | None:
        return self.area


class Negative(Expression):
    def __init__(self, inner: Expression) -> None:
        self.inner = inner

    def evaluate(self, values: Values) -> Value:
        value = self.inner.evaluate(values)
        if value.is_error():
            return value
        if not value.is_numeric():
            return error_value(VALUE)
        return number_value(-value.number)


class Operation(Expression):
    """Two sides with an operator between them."""

    def __init__(self, operator: str, left: Expression, right: Expression) -> None:
        self.operator = operator
        self.left = left
        self.right = right

    def evaluate(self, values: Values) -> Value:
        left = self.left.evaluate(values)
        if left.is_error():
            return left
        right = self.right.evaluate(values)
        if right.is_error():
            return right
        if self.operator == "&":
            return text_value(left.as_text() + right.as_text())
        if self.operator in COMPARISONS:
            return compare(self.operator, left, right)
        return calculate(self.operator, left, right)


def calculate(operator: str, left: Value, right: Value) -> Value:
    if not left.is_numeric() or not right.is_numeric():
        return error_value(VALUE)
    if operator == "+":
        return number_value(left.number + right.number)
    if operator == "-":
        return number_value(left.number - right.number)
    if operator == "*":
        return number_value(left.number * right.number)
    if right.number == 0:
        return error_value(DIVISION)
    return number_value(left.number / right.number)


def compare(operator: str, left: Value, right: Value) -> Value:
    """Compares two values that are no errors."""
    first = fill_empty(left, right)
    second = fill_empty(right, left)
    if first.kind != second.kind:
        if operator == "=" or operator == "<>":
            return truth_value(operator == "<>")
        return error_value(VALUE)
    if first.kind == NUMBER:
        equal = first.number == second.number
        less = first.number < second.number
    else:
        # This is right for truth values too: "FALSE" comes before "TRUE".
        equal = first.text == second.text
        less = first.text < second.text
    if operator == "=":
        return truth_value(equal)
    if operator == "<>":
        return truth_value(not equal)
    if operator == "<":
        return truth_value(less)
    if operator == "<=":
        return truth_value(less or equal)
    if operator == ">":
        return truth_value(not less and not equal)
    return truth_value(not less)


def fill_empty(value: Value, other: Value) -> Value:
    """What an empty side of a comparison counts as beside the other."""
    if value.kind != EMPTY:
        return value
    if other.kind == TEXT:
        return text_value("")
    return number_value(ZERO)
