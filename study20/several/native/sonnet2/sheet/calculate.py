"""Works out the values of all cells of a document."""
from fractions import Fraction

from address import Area, cell_of_key
from cycles import order_cells
from document import Document
from formula import nodes
from formula.lexer import FormulaError
from formula.nodes import Node, referenced_areas
from formula.parser import parse_formula, parse_number
from evaluate import Evaluator
from values import (EMPTY, Value, bool_value, empty_value, error_value,
                    number_value, text_value)


def is_number(content: str) -> bool:
    body = content[1:] if content.startswith("-") else content
    parts = body.split(".")
    if len(parts) > 2:
        return False
    for part in parts:
        if part == "":
            return False
        for char in part:
            if char not in "0123456789":
                return False
    return True


def plain_value(content: str) -> Value:
    """The value of a content that is not a formula."""
    if is_number(content):
        return number_value(parse_number(content))
    if content == "TRUE" or content == "FALSE":
        return bool_value(content == "TRUE")
    if content.startswith("'"):
        return text_value(content[1:])
    return text_value(content)


def formula_uses(areas: list[Area], formula_keys: list[int],
                 formulas: dict[int, Node]) -> list[int]:
    """The formula cells inside any of the areas."""
    used: list[int] = []
    for area in areas:
        if area.size() <= len(formula_keys):
            for key in area.keys():
                if key in formulas:
                    used.append(key)
        else:
            for key in formula_keys:
                cell = cell_of_key(key)
                if area.contains(cell.column, cell.row):
                    used.append(key)
    return used


def calculate(document: Document) -> dict[int, Value]:
    """The value of every cell that the file has."""
    values: dict[int, Value] = {}
    formulas: dict[int, Node] = {}
    for key, content in document.cells.items():
        if not content.startswith("="):
            values[key] = plain_value(content)
            continue
        try:
            formulas[key] = parse_formula(content[1:])
        except FormulaError:
            values[key] = error_value("#SYNTAX!")
    formula_keys = list(formulas.keys())
    uses: dict[int, list[int]] = {}
    for key in formula_keys:
        areas: list[Area] = []
        referenced_areas(formulas[key], areas)
        uses[key] = formula_uses(areas, formula_keys, formulas)
    ordering = order_cells(uses)
    for key in ordering.circular:
        values[key] = error_value("#CYCLE!")
    evaluator = Evaluator(values)
    for key in ordering.order:
        if key in ordering.circular:
            continue
        value = evaluator.evaluate(formulas[key])
        if value.kind == EMPTY:
            value = number_value(Fraction(0))
        values[key] = value
    return values


def value_at(values: dict[int, Value], key: int) -> Value:
    if key in values:
        return values[key]
    return empty_value()
