"""Works out one syntax tree. The cells it refers to must be known already."""
from ..values import NAME, REF, VALUE, ErrorValue, FormulaError
from . import nodes, operators
from .functions import FUNCTIONS


class Evaluator:
    def __init__(self, cell_values):
        """cell_values maps the Cell of every non-empty cell to its value."""
        self.cell_values = cell_values

    def read(self, cell):
        value = self.cell_values.get(cell)
        if isinstance(value, ErrorValue):
            raise FormulaError(value)
        return value

    def cells_in(self, area):
        """The non-empty cells of an area, row by row."""
        if area.size <= len(self.cell_values):
            return [cell for cell in area.cells() if cell in self.cell_values]
        top, bottom = area.top_left, area.bottom_right
        return sorted(
            cell for cell in self.cell_values
            if top.row <= cell.row <= bottom.row
            and top.column <= cell.column <= bottom.column)

    def evaluate(self, node):
        if isinstance(node, nodes.Literal):
            return node.value
        if isinstance(node, nodes.Reference):
            if node.area.size != 1:
                raise FormulaError(VALUE)
            return self.read(node.area.top_left)
        if isinstance(node, nodes.LostReference):
            raise FormulaError(REF)
        if isinstance(node, nodes.Negate):
            number = operators.as_number(self.evaluate(node.operand))
            return -number if node.times % 2 else number
        if isinstance(node, nodes.Chain):
            result = self.evaluate(node.first)
            for sign, operand in node.rest:
                result = operators.apply(sign, result, self.evaluate(operand))
            return result
        return self.call(node)

    def call(self, node):
        function = FUNCTIONS.get(node.name)
        if function is None:
            raise FormulaError(NAME)
        if not function.accepts(len(node.arguments)):
            raise FormulaError(VALUE)
        return function.run(self, node.arguments)
