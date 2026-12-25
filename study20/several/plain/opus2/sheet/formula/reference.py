"""References as they are written in formulas."""

import re
from dataclasses import dataclass, replace

from workbook.address import ROW_PATTERN, Area, Cell, column_letter, column_number

CORNER_PATTERN = rf"\$?[A-Z]\$?{ROW_PATTERN}"
LOST = "#REF!"

_CORNER = re.compile(r"(\$?)([A-Z])(\$?)([0-9]+)")


@dataclass(frozen=True)
class Corner:
    cell: Cell
    column_fixed: bool
    row_fixed: bool

    @classmethod
    def parse(cls, text):
        column_sign, letter, row_sign, row = _CORNER.fullmatch(text).groups()
        return cls(Cell(int(row), column_number(letter)), bool(column_sign), bool(row_sign))

    def moved(self, rows, columns):
        cell = self.cell.moved(0 if self.row_fixed else rows, 0 if self.column_fixed else columns)
        return replace(self, cell=cell)

    def __str__(self):
        column_sign = "$" if self.column_fixed else ""
        row_sign = "$" if self.row_fixed else ""
        return f"{column_sign}{column_letter(self.cell.column)}{row_sign}{self.cell.row}"


@dataclass(frozen=True)
class Reference:
    """One or two corners, or none if the reference is lost (`#REF!`)."""

    corners: tuple

    @classmethod
    def parse(cls, text):
        """Read a reference whose form the lexer has checked."""
        if text == LOST:
            return cls(())
        return cls(tuple(Corner.parse(part) for part in text.split(":")))

    @property
    def is_lost(self):
        return not self.corners

    @property
    def area(self):
        return Area.between(self.corners[0].cell, self.corners[-1].cell)

    def moved(self, rows, columns):
        corners = tuple(corner.moved(rows, columns) for corner in self.corners)
        return Reference(corners if all(corner.cell.exists() for corner in corners) else ())

    def __str__(self):
        return LOST if self.is_lost else ":".join(map(str, self.corners))
