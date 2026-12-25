"""Copying an area, with the references in its formulas moved along."""

from formula.lexer import REFERENCE, tokenize
from formula.parser import is_formula, parse_content
from formula.reference import Reference


def fits(area, target):
    rows, columns = _distance(area, target)
    return area.last.moved(rows, columns).exists()


def copy_area(sheet, area, target):
    rows, columns = _distance(area, target)
    copied = [(cell, sheet.contents.get(cell, "")) for cell in area.cells()]
    for cell, content in copied:
        sheet.put(cell.moved(rows, columns), _move_content(content, rows, columns))


def _distance(area, target):
    return target.row - area.first.row, target.column - area.first.column


def _move_content(content, rows, columns):
    if not is_formula(content) or parse_content(content) is None:
        return content
    return "=" + "".join(
        str(Reference.parse(token.text).moved(rows, columns)) if token.kind == REFERENCE else token.text
        for token in tokenize(content[1:], keep_space=True)
    )
