"""Moves the references of a formula that is copied to another cell."""

from formula import lexer
from formula.lexer import FormulaSyntaxError, tokenize
from formula.parser import parse_formula
from places import LAST_COLUMN, LAST_ROW, column_letter, column_number


def _move_corner(corner: str, rows: int, columns: int) -> str:
    """The moved corner, or an empty text if it leaves the sheet."""
    fixed_column = corner.startswith("$")
    rest = corner[1:] if fixed_column else corner
    column = column_number(rest[0])
    fixed_row = rest[1] == "$"
    row = int(rest[2:]) if fixed_row else int(rest[1:])
    if not fixed_column:
        column += columns
    if not fixed_row:
        row += rows
    if not (1 <= column <= LAST_COLUMN and 1 <= row <= LAST_ROW):
        return ""
    column_mark = "$" if fixed_column else ""
    row_mark = "$" if fixed_row else ""
    return f"{column_mark}{column_letter(column)}{row_mark}{row}"


def _move_reference(reference: str, rows: int, columns: int) -> str:
    corners = [_move_corner(corner, rows, columns) for corner in reference.split(":")]
    if "" in corners:
        return lexer.LOST
    return ":".join(corners)


def move_formula(text: str, rows: int, columns: int) -> str:
    """The formula text (after its `=`) as it reads after the move.

    A wrong formula stays as it is.
    """
    try:
        parse_formula(text)
    except FormulaSyntaxError:
        return text
    parts: list[str] = []
    done = 0
    for token in tokenize(text):
        if token.kind == lexer.REFERENCE:
            parts.append(text[done : token.start])
            parts.append(_move_reference(token.text, rows, columns))
            done = token.start + len(token.text)
    parts.append(text[done:])
    return "".join(parts)
