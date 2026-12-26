"""Cells and areas.

A cell is known by one number, row * 100 + column, with column 0 for A, so that
numbers in order go through the sheet row by row.
"""

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"


def cell_id(column, row):
    return row * 100 + column


def column_of(cell):
    return cell % 100


def row_of(cell):
    return cell // 100


def cell_name(cell):
    return LETTERS[column_of(cell)] + str(row_of(cell))


def is_row_text(text):
    if len(text) < 1 or len(text) > 3 or text[0] == "0":
        return False
    for char in text:
        if char not in DIGITS:
            return False
    return True


def parse_cell(text):
    """The cell that `text` names, or -1."""
    if len(text) < 2 or text[0] not in LETTERS or not is_row_text(text[1:]):
        return -1
    return cell_id(LETTERS.index(text[0]), int(text[1:]))


class Area:
    """A rectangle of cells, from the top left to the bottom right corner."""

    def __init__(self, first, second):
        self.left = min(column_of(first), column_of(second))
        self.right = max(column_of(first), column_of(second))
        self.top = min(row_of(first), row_of(second))
        self.bottom = max(row_of(first), row_of(second))

    def width(self):
        return self.right - self.left + 1

    def height(self):
        return self.bottom - self.top + 1

    def size(self):
        return self.width() * self.height()

    def contains(self, cell):
        return self.left <= column_of(cell) <= self.right and self.top <= row_of(cell) <= self.bottom

    def position(self, cell):
        """The place of a cell when counting row by row from 0."""
        return (row_of(cell) - self.top) * self.width() + column_of(cell) - self.left

    def cell_at(self, position):
        return cell_id(self.left + position % self.width(), self.top + position // self.width())


def parse_area(text):
    """An Area for `A1` or `A1:C5`, or None."""
    pieces = text.split(":")
    if len(pieces) > 2:
        return None
    first = parse_cell(pieces[0])
    second = parse_cell(pieces[-1])
    if first == -1 or second == -1:
        return None
    return Area(first, second)
