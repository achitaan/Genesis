"""Changing the references of a formula that is copied."""
import re

from ..refs import COLUMNS, fits
from .lexer import WrongFormula, tokens
from .parser import parse

_CORNER = re.compile(r"(\$?)([A-Z])(\$?)([0-9]+)")


def _move_corner(corner, rows, columns):
    """The moved corner, or None if it would leave the sheet."""
    column_fixed, letter, row_fixed, row = _CORNER.fullmatch(corner).groups()
    column = COLUMNS.index(letter) + (0 if column_fixed else columns)
    row = int(row) + (0 if row_fixed else rows)
    if not fits(row, column):
        return None
    return "%s%s%s%d" % (column_fixed, COLUMNS[column], row_fixed, row)


def _move_reference(text, rows, columns):
    corners = [_move_corner(c, rows, columns) for c in text.split(":")]
    return "#REF!" if None in corners else ":".join(corners)


def move_formula(formula, rows, columns):
    """formula moved by so many rows and columns; wrong ones stay."""
    try:
        parse(formula)
    except WrongFormula:
        return formula
    # from the right, so that the positions further left stay valid
    for token in reversed(tokens(formula)):
        if token.kind == "ref":
            formula = (formula[:token.start]
                       + _move_reference(token.text, rows, columns)
                       + formula[token.end:])
    return formula
