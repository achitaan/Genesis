"""Works out the values of all cells of a sheet."""

from fractions import Fraction

import formula
from errors import CYCLE, DIVISION, NAME, REF, VALUE, CellError
from functions import FUNCTIONS
from values import as_number, compare, constant, show


class Evaluator:
    def __init__(self, sheet):
        self.sheet = sheet
        self.trees = {}
        self.values = {}
        for cell, content in sheet.cells.items():
            if not content.startswith("="):
                self.values[cell] = constant(content)
                continue
            try:
                self.trees[cell] = formula.parse(content[1:])
            except CellError as error:
                self.values[cell] = error
        self.used = {cell: self._used_by(tree) for cell, tree in self.trees.items()}
        for cell in self.trees:
            if self._reaches_itself(cell):
                self.values[cell] = CellError(CYCLE)

    def _used_by(self, tree):
        """The cells with formulas that a formula mentions."""
        return {cell for area in formula.areas(tree) for cell in area.cells() if cell in self.trees}

    def _reaches_itself(self, start):
        seen, waiting = set(), [start]
        while waiting:
            for cell in self.used.get(waiting.pop(), ()):
                if cell == start:
                    return True
                if cell not in seen:
                    seen.add(cell)
                    waiting.append(cell)
        return False

    def cell_value(self, cell):
        """The value of a cell, which may be a CellError object."""
        if cell not in self.values:
            if cell not in self.trees:
                return None
            try:
                value = self.value_of(self.trees[cell])
                self.values[cell] = Fraction(0) if value is None else value
            except CellError as error:
                self.values[cell] = error
        return self.values[cell]

    def checked(self, cell):
        value = self.cell_value(cell)
        if isinstance(value, CellError):
            raise CellError(value.code)
        return value

    @staticmethod
    def area_of(tree):
        """The area a reference stands for, None for anything else."""
        return tree.area if isinstance(tree, formula.Reference) else None

    def value_of(self, tree):
        if isinstance(tree, formula.Constant):
            return tree.value
        if isinstance(tree, formula.Lost):
            raise CellError(REF)
        if isinstance(tree, formula.Negative):
            return -as_number(self.value_of(tree.operand))
        if isinstance(tree, formula.Operation):
            return self._operation(tree)
        if isinstance(tree, formula.Call):
            return self._call(tree)
        area = tree.area
        if area.first != area.last:
            raise CellError(VALUE)
        return self.checked(area.first)

    def _operation(self, tree):
        left, right = self.value_of(tree.left), self.value_of(tree.right)
        if tree.sign == "&":
            return show(left) + show(right)
        if tree.sign in formula.COMPARISONS:
            return compare(tree.sign, left, right)
        left, right = as_number(left), as_number(right)
        if tree.sign == "/":
            if right == 0:
                raise CellError(DIVISION)
            return left / right
        return {"+": left + right, "-": left - right, "*": left * right}[tree.sign]

    def _call(self, tree):
        if tree.function not in FUNCTIONS:
            raise CellError(NAME)
        function, fewest, most = FUNCTIONS[tree.function]
        count = len(tree.arguments)
        if count < fewest or (most is not None and count > most):
            raise CellError(VALUE)
        return function(self, tree.arguments)
