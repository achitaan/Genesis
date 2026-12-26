"""Changes the references of a formula that is copied to another cell."""

import re

from addresses import Cell
from formulas.lexer import FormulaSyntaxError, split_formula
from formulas.parser import parse_formula

CORNER = re.compile(r"(\$?)([A-Z])(\$?)([0-9]+)")
BROKEN = "#REF!"


def move_content(content, rows, columns):
    """The content of a cell after a copy that many rows and columns away."""
    if not content.startswith("="):
        return content
    try:
        parse_formula(content)
    except FormulaSyntaxError:
        return content
    return "=" + "".join(
        _move_reference(token.text, rows, columns)
        if token.kind == "reference"
        else token.text
        for token in split_formula(content)
    )


def _move_reference(text, rows, columns):
    corners = [_move_corner(corner, rows, columns) for corner in text.split(":")]
    return BROKEN if None in corners else ":".join(corners)


def _move_corner(text, rows, columns):
    """Returns the new corner, or None if it is not on the sheet."""
    fixed_column, letter, fixed_row, number = CORNER.fullmatch(text).groups()
    cell = Cell.parse(letter + number).moved(
        0 if fixed_row else rows, 0 if fixed_column else columns
    )
    if not cell.is_on_sheet:
        return None
    name = str(cell)
    return f"{fixed_column}{name[0]}{fixed_row}{name[1:]}"
