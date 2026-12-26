"""Cells and areas of the sheet."""

import re
from typing import NamedTuple

COLUMNS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
LAST_ROW = 999
CELL = re.compile(r"([A-Z])([1-9][0-9]{0,2})")


class Cell(NamedTuple):
    """The place of a cell. Cells are ordered row by row; A is column 0."""

    row: int
    column: int

    @classmethod
    def parse(cls, text):
        """Reads a cell such as `B12`; raises ValueError."""
        match = CELL.fullmatch(text)
        if not match:
            raise ValueError(f"not a cell: {text!r}")
        return cls(int(match[2]), COLUMNS.index(match[1]))

    def __str__(self):
        return f"{COLUMNS[self.column]}{self.row}"

    def moved(self, rows, columns):
        return Cell(self.row + rows, self.column + columns)

    @property
    def is_on_sheet(self):
        return 1 <= self.row <= LAST_ROW and 0 <= self.column < len(COLUMNS)


class Area(NamedTuple):
    """A rectangle of cells, given by its first and last cell."""

    first: Cell
    last: Cell

    @classmethod
    def between(cls, one, other):
        """The area with these opposite corners."""
        rows = sorted((one.row, other.row))
        columns = sorted((one.column, other.column))
        return cls(Cell(rows[0], columns[0]), Cell(rows[1], columns[1]))

    @classmethod
    def parse(cls, text):
        """Reads `A1` or `A1:C5`; raises ValueError."""
        one, colon, other = text.partition(":")
        return cls.between(Cell.parse(one), Cell.parse(other if colon else one))

    @property
    def rows(self):
        return range(self.first.row, self.last.row + 1)

    @property
    def columns(self):
        return range(self.first.column, self.last.column + 1)

    @property
    def size(self):
        return len(self.rows) * len(self.columns)

    def __contains__(self, cell):
        return cell.row in self.rows and cell.column in self.columns

    def cells(self):
        """All cells, row by row."""
        for row in self.rows:
            for column in self.columns:
                yield Cell(row, column)
