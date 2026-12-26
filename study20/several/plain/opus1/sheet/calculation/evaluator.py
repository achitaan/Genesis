"""Works out one formula from the values of other cells."""

from fractions import Fraction

from calculation import functions, operators
from calculation.values import REF, VALUE, ErrorValue, FormulaError, to_number
from formulas.nodes import (
    BrokenReference, Call, Chain, Literal, Negation, Reference,
)


class Evaluator:
    def __init__(self, values):
        """values maps cells to their values; it may still grow."""
        self._values = values

    def formula_value(self, node):
        """The value of a cell with this formula."""
        try:
            value = self.evaluate(node)
        except FormulaError as error:
            return ErrorValue(error.code)
        return Fraction(0) if value is None else value

    def stored_value(self, cell):
        """The value of a cell, which may be an ErrorValue."""
        return self._values.get(cell)

    def cell_value(self, cell):
        """The value of a cell; an error in it is raised."""
        value = self.stored_value(cell)
        if isinstance(value, ErrorValue):
            raise FormulaError(value.code)
        return value

    def evaluate(self, node):
        """Returns the value of a node or raises FormulaError."""
        match node:
            case Literal(value):
                return value
            case Reference(area):
                if area.size > 1:
                    raise FormulaError(VALUE)
                return self.cell_value(area.first)
            case BrokenReference():
                raise FormulaError(REF)
            case Negation(operand):
                return -to_number(self.evaluate(operand))
            case Chain(first, rest):
                value = self.evaluate(first)
                for sign, operand in rest:
                    value = operators.apply(sign, value, self.evaluate(operand))
                return value
            case Call(name, arguments):
                return functions.call(self, name, arguments)
        raise TypeError(f"unknown node {node!r}")
