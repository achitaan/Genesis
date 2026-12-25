"""Copying an area, moving the references of its formulas along."""
import re

from .content import formula_source
from .formula.parser import parse
from .formula.tokens import tokenize
from .refs import LETTERS, MAX_ROW, Area, Cell

_CORNER = re.compile(r"(\$?)([A-Z])(\$?)([0-9]+)")


class DoesNotFit(Exception):
    pass


def copy_area(sheet, source, target):
    """Copy the area source so that its top left corner comes to target."""
    rows = target.row - source.top_left.row
    columns = target.column - source.top_left.column
    if (source.bottom_right.row + rows > MAX_ROW
            or source.bottom_right.column + columns >= len(LETTERS)):
        raise DoesNotFit()
    copied = {
        Cell(cell.row + rows, cell.column + columns):
            move_content(sheet.contents.get(cell, ""), rows, columns)
        for cell in source.cells()
    }
    for cell, content in copied.items():
        sheet.put(cell, content)


def move_content(content, rows, columns):
    source = formula_source(content)
    if source is None or parse(source) is None:
        return content
    pieces = []
    done = 0
    for token in tokenize(source):
        if token.kind == "reference":
            pieces.append(source[done:token.start])
            pieces.append(_move_reference(token.text, rows, columns))
            done = token.end
    pieces.append(source[done:])
    return "=" + "".join(pieces)


def _move_reference(text, rows, columns):
    corners = []
    for corner in text.split(":"):
        fixed_column, letter, fixed_row, digits = _CORNER.fullmatch(corner).groups()
        column = LETTERS.index(letter) + (0 if fixed_column else columns)
        row = int(digits) + (0 if fixed_row else rows)
        if not (0 <= column < len(LETTERS) and 1 <= row <= MAX_ROW):
            return "#REF!"
        corners.append(f"{fixed_column}{LETTERS[column]}{fixed_row}{row}")
    return ":".join(corners)
