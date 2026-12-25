"""Working out the cells of a sheet in the right order."""

import re
from fractions import Fraction

from formula.cycles import dependency_order
from formula.evaluator import Evaluator
from formula.parser import is_formula, parse_content
from formula.values import CYCLE, EMPTY, SYNTAX, FormulaError

_NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")


class Calculator:
    def __init__(self, sheet):
        self._values = {}
        self._formulas = {}
        self._evaluator = Evaluator(self._value_of)
        for cell, content in sheet.contents.items():
            if not is_formula(content):
                self._values[cell] = _constant(content)
            elif formula := parse_content(content):
                self._formulas[cell] = formula
            else:
                self._values[cell] = SYNTAX

    def values(self, cells):
        """The values of these cells, by cell; cells the sheet lacks are EMPTY."""
        wanted = [cell for cell in cells if cell in self._formulas and cell not in self._values]
        for cell, on_circle in dependency_order(wanted, self._uses):
            self._values[cell] = CYCLE if on_circle else self._evaluate(self._formulas[cell])
        return {cell: self._value_of(cell) for cell in cells}

    def _value_of(self, cell):
        return self._values.get(cell, EMPTY)

    def _uses(self, cell):
        """The cells with formulas that the formula of this cell refers to."""
        return [used for area in self._formulas[cell].areas for used in area.cells() if used in self._formulas]

    def _evaluate(self, formula):
        try:
            value = self._evaluator.evaluate(formula.expression)
        except FormulaError as error:
            return error.error
        return Fraction(0) if value is EMPTY else value


def _constant(content):
    """The value of a content that is not a formula."""
    if _NUMBER.fullmatch(content):
        return Fraction(content)
    if content in ("TRUE", "FALSE"):
        return content == "TRUE"
    return content.removeprefix("'")
