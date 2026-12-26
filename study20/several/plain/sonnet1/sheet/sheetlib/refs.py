"""Cells and areas. A cell is (row, column), the column counted from 0."""
import re
from dataclasses import dataclass

MAX_ROW = 999
COLUMNS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

CELL_PATTERN = r"[A-Z][1-9][0-9]{0,2}"
_CELL = re.compile(CELL_PATTERN)


def parse_cell(text):
    """(row, column), or None if text is not a cell."""
    if not _CELL.fullmatch(text):
        return None
    return int(text[1:]), COLUMNS.index(text[0])


def cell_name(cell):
    return "%s%d" % (COLUMNS[cell[1]], cell[0])


def fits(row, column):
    return 1 <= row <= MAX_ROW and 0 <= column < len(COLUMNS)


@dataclass(frozen=True)
class Area:
    top: int
    left: int
    bottom: int
    right: int

    @classmethod
    def between(cls, one, other):
        return cls(min(one[0], other[0]), min(one[1], other[1]),
                   max(one[0], other[0]), max(one[1], other[1]))

    @property
    def rows(self):
        return range(self.top, self.bottom + 1)

    @property
    def columns(self):
        return range(self.left, self.right + 1)

    @property
    def size(self):
        return len(self.rows) * len(self.columns)

    def __contains__(self, cell):
        return cell[0] in self.rows and cell[1] in self.columns

    def cell_at(self, position):
        """The cell at a position counted row by row from 0."""
        row, column = divmod(position, len(self.columns))
        return self.top + row, self.left + column

    def cells(self):
        return (self.cell_at(n) for n in range(self.size))

    def occupied(self, cells):
        """Those of the given cells (a dict or set) in the area, row by row."""
        if self.size <= len(cells):
            return [c for c in self.cells() if c in cells]
        return sorted(c for c in cells if c in self)


def parse_area(text):
    corners = [parse_cell(part) for part in text.split(":")]
    if len(corners) > 2 or None in corners:
        return None
    return Area.between(corners[0], corners[-1])
