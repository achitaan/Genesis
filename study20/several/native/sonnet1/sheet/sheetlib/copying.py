"""Moving the references of a formula when it is copied."""
from sheetlib.address import LETTERS
from sheetlib.formula import parse_formula


def moved_corner(corner, columns, rows):
    """The text of a corner after the move, or None if it leaves the sheet."""
    column = corner.column if corner.column_fixed else corner.column + columns
    row = corner.row if corner.row_fixed else corner.row + rows
    if column < 0 or column > 25 or row < 1 or row > 999:
        return None
    text = "$" if corner.column_fixed else ""
    text += LETTERS[column]
    if corner.row_fixed:
        text += "$"
    return text + str(row)


def moved_reference(corners, columns, rows):
    parts = []
    for corner in corners:
        part = moved_corner(corner, columns, rows)
        if part is None:
            return "#REF!"
        parts.append(part)
    return ":".join(parts)


def moved_content(content, columns, rows):
    """The content of a cell moved by `columns` and `rows`."""
    if not content.startswith("="):
        return content
    body = content[1:]
    formula = parse_formula(body)
    if formula.root is None:
        return content
    result = "="
    done = 0
    for token in formula.tokens:
        if token.kind == "ref":
            result += body[done:token.start] + moved_reference(token.corners, columns, rows)
            done = token.end
    return result + body[done:]
