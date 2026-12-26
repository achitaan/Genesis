"""Working out one expression."""

from formula.functions import FUNCTIONS
from formula.nodes import Call, Constant, Negation, Operation
from formula.operators import OPERATORS
from formula.values import BAD_REFERENCE, NAME, VALUE, Error, FormulaError, as_number


class Evaluator:
    """Works out expressions; `value_of(cell)` tells the values of cells."""

    def __init__(self, value_of):
        self.value_of = value_of

    def evaluate(self, node):
        """The value of an expression; an error is raised as FormulaError."""
        if isinstance(node, Constant):
            return node.value
        if isinstance(node, Operation):
            left = self.evaluate(node.left)
            right = self.evaluate(node.right)
            return OPERATORS[node.sign](left, right)
        if isinstance(node, Negation):
            return -as_number(self.evaluate(node.operand))
        if isinstance(node, Call):
            return self._call(node)
        return self._single_cell(node.reference)

    def area_values(self, reference):
        """The values of all cells of a reference, row by row, errors included."""
        if reference.is_lost:
            raise FormulaError(BAD_REFERENCE)
        return [self.value_of(cell) for cell in reference.area.cells()]

    def _single_cell(self, reference):
        if reference.is_lost:
            raise FormulaError(BAD_REFERENCE)
        if reference.area.size > 1:
            raise FormulaError(VALUE)
        value = self.value_of(reference.area.first)
        if isinstance(value, Error):
            raise FormulaError(value)
        return value

    def _call(self, node):
        function = FUNCTIONS.get(node.function)
        if function is None:
            raise FormulaError(NAME)
        if not function.accepts(len(node.arguments)):
            raise FormulaError(VALUE)
        return function.run(self, node.arguments)
