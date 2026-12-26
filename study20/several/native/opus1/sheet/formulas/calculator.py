"""Works out the values of all cells of a sheet."""

from cells.numbers import parse_number
from cells.positions import Position
from cells.sheetfile import Sheet
from errors import FormulaError
from formulas.expressions import Values
from formulas.order import CalculationOrder
from formulas.parser import Formula, parse_formula
from formulas.values import (
    CYCLE,
    EMPTY,
    SYNTAX,
    ZERO,
    Value,
    error_value,
    number_value,
    text_value,
    truth_value,
)


def calculate_sheet(sheet: Sheet) -> Values:
    values = Values()
    formulas: dict[Position, Formula] = {}
    for position, content in sheet.contents.items():
        if not content.startswith("="):
            values.known[position] = plain_value(content)
            continue
        try:
            formulas[position] = parse_formula(content)
        except FormulaError:
            values.known[position] = error_value(SYNTAX)
    references: dict[Position, list[Position]] = {}
    for position, formula in formulas.items():
        references[position] = referred_formulas(formula, formulas)
    order = CalculationOrder(references)
    for position in order.order:
        if position in order.on_circle:
            values.known[position] = error_value(CYCLE)
        else:
            values.known[position] = formula_value(formulas[position], values)
    return values


def plain_value(content: str) -> Value:
    """The value of a content that is no formula."""
    number = parse_number(content)
    if number is not None:
        return number_value(number)
    if content == "TRUE" or content == "FALSE":
        return truth_value(content == "TRUE")
    if content.startswith("'"):
        return text_value(content[1:])
    return text_value(content)


def formula_value(formula: Formula, values: Values) -> Value:
    value = formula.expression.evaluate(values)
    if value.kind == EMPTY:
        return number_value(ZERO)
    return value


def referred_formulas(formula: Formula, formulas: dict[Position, Formula]) -> list[Position]:
    """The cells with formulas to which a formula refers."""
    result: list[Position] = []
    for area in formula.areas:
        for position in area.positions():
            if position in formulas:
                result.append(position)
    return result
