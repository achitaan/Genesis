"""Works out all cells of a sheet."""

from calculation.evaluator import Evaluator
from calculation.ordering import order_cells
from calculation.values import CYCLE, SYNTAX, ErrorValue, constant_value
from formulas.lexer import FormulaSyntaxError
from formulas.parser import parse_formula


def calculate(contents):
    """Maps the cells to their values; contents maps them to their contents."""
    values = {}
    nodes = {}
    areas = {}
    for cell, content in contents.items():
        if not content.startswith("="):
            values[cell] = constant_value(content)
            continue
        try:
            nodes[cell], areas[cell] = parse_formula(content)
        except FormulaSyntaxError:
            values[cell] = ErrorValue(SYNTAX)

    references = {cell: _formulas_in(areas[cell], nodes) for cell in nodes}
    ordered, circular = order_cells(references)
    evaluator = Evaluator(values)
    for cell in circular:
        values[cell] = ErrorValue(CYCLE)
    for cell in ordered:
        if cell not in circular:
            values[cell] = evaluator.formula_value(nodes[cell])
    return values


def _formulas_in(areas, formulas):
    """The cells of the areas that have formulas."""
    found = set()
    for area in areas:
        if area.size < len(formulas):
            found.update(cell for cell in area.cells() if cell in formulas)
        else:
            found.update(cell for cell in formulas if cell in area)
    return found
