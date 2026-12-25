"""Working out a tree.

values is {cell: value} for all cells that the tree refers to and that are
not empty; an error value is a CellError.
"""
from ..values import (DIV, REF, VALUE, CellError, compare, number, show)
from .functions import call


class Evaluator:
    def __init__(self, values):
        self.values = values

    def cell(self, cell):
        """The value of a cell; raises if it is an error."""
        value = self.values.get(cell)
        if isinstance(value, CellError):
            raise CellError(value.code)
        return value

    def evaluate(self, node):
        kind = node[0]
        if kind == "value":
            return node[1]
        if kind == "ref":
            area = node[1]
            if area.size != 1:
                raise CellError(VALUE)
            return self.cell(area.cell_at(0))
        if kind == "referr":
            raise CellError(REF)
        if kind == "call":
            return call(self, node[1], node[2])
        if kind == "neg":
            value = number(self.evaluate(node[2]))
            return -value if node[1] % 2 else value
        result = self.evaluate(node[1])
        for sign, operand in node[2]:
            result = _apply(sign, result, self.evaluate(operand))
        return result


def _apply(sign, left, right):
    if sign == "&":
        return show(left) + show(right)
    if sign not in ("+", "-", "*", "/"):
        return compare(sign, left, right)
    left, right = number(left), number(right)
    if sign == "+":
        return left + right
    if sign == "-":
        return left - right
    if sign == "*":
        return left * right
    if right == 0:
        raise CellError(DIV)
    return left / right
