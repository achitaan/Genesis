"""Changes the references of a formula that is copied to another cell."""

from cells.positions import COLUMNS, LAST_ROW
from errors import FormulaError
from formulas.parser import parse_formula
from formulas.tokens import BAD_REFERENCE_TEXT, REFERENCE, parse_corner, split_tokens


def move_content(content: str, rows: int, columns: int) -> str:
    """The content for a cell that is so many rows and columns away."""
    if not content.startswith("="):
        return content
    try:
        parse_formula(content)
    except FormulaError:
        return content
    pieces: list[str] = []
    done = 0
    for token in split_tokens(content):
        if token.kind == REFERENCE:
            pieces.append(content[done:token.start])
            pieces.append(move_reference(token.text, rows, columns))
            done = token.end()
    pieces.append(content[done:])
    return "".join(pieces)


def move_reference(reference: str, rows: int, columns: int) -> str:
    corners: list[str] = []
    for corner in reference.split(":"):
        moved = move_corner(corner, rows, columns)
        if moved == "":
            return BAD_REFERENCE_TEXT
        corners.append(moved)
    return ":".join(corners)


def move_corner(corner: str, rows: int, columns: int) -> str:
    """The moved corner, or an empty text if it leaves the sheet."""
    position = parse_corner(corner)
    if position is None:
        return ""
    row, column = position
    column_sign = "$" if corner.startswith("$") else ""
    row_sign = "$" if "$" in corner[1:] else ""
    if column_sign == "":
        column += columns
    if row_sign == "":
        row += rows
    if column < 0 or column >= len(COLUMNS) or row < 1 or row > LAST_ROW:
        return ""
    return column_sign + COLUMNS[column] + row_sign + str(row)
