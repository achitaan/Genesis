"""Moves the references of a formula, as `copy` needs it."""
from address import COLUMNS, MAX_COLUMN, MAX_ROW, column_number
from formula import lexer
from formula.lexer import FormulaError, tokenize
from formula.parser import parse_formula


def shift_corner(corner: str, right: int, down: int) -> str:
    """The moved corner, or the empty text if it leaves the sheet."""
    position = 0
    column_fixed = corner[position] == "$"
    if column_fixed:
        position += 1
    column = column_number(corner[position])
    position += 1
    row_fixed = corner[position] == "$"
    if row_fixed:
        position += 1
    row = int(corner[position:])
    if not column_fixed:
        column += right
    if not row_fixed:
        row += down
    if column < 1 or column > MAX_COLUMN or row < 1 or row > MAX_ROW:
        return ""
    result = "$" if column_fixed else ""
    result += COLUMNS[column - 1]
    if row_fixed:
        result += "$"
    return result + str(row)


def shift_reference(text: str, right: int, down: int) -> str:
    moved: list[str] = []
    for corner in text.split(":"):
        result = shift_corner(corner, right, down)
        if result == "":
            return "#REF!"
        moved.append(result)
    return ":".join(moved)


def shift_content(content: str, right: int, down: int) -> str:
    """The content of a cell after it was copied that far."""
    if not content.startswith("="):
        return content
    source = content[1:]
    try:
        parse_formula(source)
    except FormulaError:
        return content
    result = "="
    done = 0
    for token in tokenize(source):
        if token.kind == lexer.REFERENCE:
            result += source[done:token.start] + shift_reference(token.text, right, down)
            done = token.end
    return result + source[done:]
