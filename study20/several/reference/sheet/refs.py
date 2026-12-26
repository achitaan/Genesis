"""Cells, areas and written references, and how references are copied."""

import re
from dataclasses import dataclass

from errors import REF

COLUMNS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
LAST_ROW = 999
REFERENCE = r"\$?[A-Z]\$?[1-9][0-9]{0,2}"
CELL = re.compile(r"([A-Z])([1-9][0-9]{0,2})")
PARTS = re.compile(r"(\$?)([A-Z])(\$?)([0-9]+)")


@dataclass(frozen=True, order=True)
class Cell:
    """Row first, so that sorting gives reading order. Columns count from 0."""
    row: int
    column: int

    def __str__(self):
        return f"{COLUMNS[self.column]}{self.row}"

    def moved(self, rows, columns):
        return Cell(self.row + rows, self.column + columns)

    def exists(self):
        return 1 <= self.row <= LAST_ROW and 0 <= self.column < len(COLUMNS)


@dataclass(frozen=True)
class Area:
    first: Cell
    last: Cell

    def rows(self):
        columns = range(self.first.column, self.last.column + 1)
        return [[Cell(row, column) for column in columns]
                for row in range(self.first.row, self.last.row + 1)]

    def cells(self):
        return [cell for row in self.rows() for cell in row]


def parse_cell(text):
    """Return the Cell written as text, or None."""
    match = CELL.fullmatch(text)
    return Cell(int(match.group(2)), COLUMNS.index(match.group(1))) if match else None


def parse_area(text):
    """Read `A1` or `A1:B3` (dollar signs allowed), or return None."""
    corners = [parse_cell(corner.replace("$", "")) for corner in text.split(":")]
    if None in corners or len(corners) > 2:
        return None
    rows = [corner.row for corner in corners]
    columns = [corner.column for corner in corners]
    return Area(Cell(min(rows), min(columns)), Cell(max(rows), max(columns)))


def copied(text, rows, columns):
    """The reference after copying its formula by an offset."""
    corners = []
    for corner in text.split(":"):
        fixed_column, letter, fixed_row, row = PARTS.fullmatch(corner).groups()
        column = COLUMNS.index(letter) + (0 if fixed_column else columns)
        row = int(row) + (0 if fixed_row else rows)
        if not Cell(row, column).exists():
            return REF
        corners.append(f"{fixed_column}{COLUMNS[column]}{fixed_row}{row}")
    return ":".join(corners)
