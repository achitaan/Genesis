"""Addresses of cells and areas."""

import re
from typing import NamedTuple

LAST_COLUMN = 26
LAST_ROW = 999
ROW_PATTERN = "[1-9][0-9]{0,2}"

_CELL = re.compile(f"([A-Z])({ROW_PATTERN})")


def column_letter(column):
    return chr(ord("A") + column - 1)


def column_number(letter):
    return ord(letter) - ord("A") + 1


class Cell(NamedTuple):
    """A cell; cells compare in reading order, row by row."""

    row: int
    column: int

    @classmethod
    def parse(cls, text):
        """The cell called `text`, or None if that is no cell."""
        match = _CELL.fullmatch(text)
        return cls(int(match[2]), column_number(match[1])) if match else None

    def exists(self):
        return 1 <= self.column <= LAST_COLUMN and 1 <= self.row <= LAST_ROW

    def moved(self, rows, columns):
        return Cell(self.row + rows, self.column + columns)

    def __str__(self):
        return f"{column_letter(self.column)}{self.row}"


class Area(NamedTuple):
    """A rectangle of cells, given by its first and its last cell."""

    first: Cell
    last: Cell

    @classmethod
    def between(cls, corner, opposite):
        rows = sorted((corner.row, opposite.row))
        columns = sorted((corner.column, opposite.column))
        return cls(Cell(rows[0], columns[0]), Cell(rows[1], columns[1]))

    @classmethod
    def parse(cls, text):
        """The area called `text`, a cell or two corners, or None if that is no area."""
        corners = [Cell.parse(part) for part in text.split(":")]
        if len(corners) > 2 or None in corners:
            return None
        return cls.between(corners[0], corners[-1])

    @property
    def rows(self):
        return range(self.first.row, self.last.row + 1)

    @property
    def columns(self):
        return range(self.first.column, self.last.column + 1)

    @property
    def size(self):
        return len(self.rows) * len(self.columns)

    def cells(self):
        """All cells, row by row."""
        return (Cell(row, column) for row in self.rows for column in self.columns)
