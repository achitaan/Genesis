"""Cell positions and areas. A cell is a (row, column) pair; column 0 is A."""
import re
from typing import NamedTuple

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
MAX_ROW = 999
CELL_PATTERN = r"[A-Z][1-9][0-9]{0,2}"


class Cell(NamedTuple):
    row: int
    column: int

    @property
    def name(self):
        return f"{LETTERS[self.column]}{self.row}"


class Area(NamedTuple):
    top_left: Cell
    bottom_right: Cell

    @classmethod
    def spanning(cls, a, b):
        return cls(Cell(min(a.row, b.row), min(a.column, b.column)),
                   Cell(max(a.row, b.row), max(a.column, b.column)))

    @property
    def rows(self):
        return range(self.top_left.row, self.bottom_right.row + 1)

    @property
    def columns(self):
        return range(self.top_left.column, self.bottom_right.column + 1)

    @property
    def size(self):
        return len(self.rows) * len(self.columns)

    def cells(self):
        """All cells, row by row."""
        for row in self.rows:
            for column in self.columns:
                yield Cell(row, column)

    def cell_at(self, index):
        row, column = divmod(index, len(self.columns))
        return Cell(self.top_left.row + row, self.top_left.column + column)


def parse_cell(text):
    """The Cell named by text, or None."""
    if not re.fullmatch(CELL_PATTERN, text):
        return None
    return Cell(int(text[1:]), LETTERS.index(text[0]))


def parse_area(text):
    """The Area named by `A1` or `A1:C5`, or None."""
    corners = [parse_cell(part) for part in text.split(":")]
    if len(corners) > 2 or None in corners:
        return None
    return Area.spanning(corners[0], corners[-1])
