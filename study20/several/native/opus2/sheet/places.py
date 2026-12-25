"""Places on the sheet: cells and areas.

A cell is a tuple (row, column), both counted from 1, so that sorting cells
gives the order "row by row".
"""

from dataclasses import dataclass

LAST_ROW = 999
LAST_COLUMN = 26
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"

Cell = tuple[int, int]


@dataclass
class Area:
    """A rectangle of cells; all four borders belong to it."""

    top: int
    left: int
    bottom: int
    right: int

    def width(self) -> int:
        return self.right - self.left + 1

    def height(self) -> int:
        return self.bottom - self.top + 1

    def size(self) -> int:
        return self.width() * self.height()

    def cells(self) -> list[Cell]:
        """All cells, row by row."""
        result: list[Cell] = []
        for row in range(self.top, self.bottom + 1):
            for column in range(self.left, self.right + 1):
                result.append((row, column))
        return result


def column_letter(column: int) -> str:
    return LETTERS[column - 1]


def column_number(letter: str) -> int:
    return LETTERS.index(letter) + 1


def cell_name(cell: Cell) -> str:
    return f"{column_letter(cell[1])}{cell[0]}"


def is_row_number(text: str) -> bool:
    if not 1 <= len(text) <= 3 or text[0] == "0":
        return False
    return all(char in DIGITS for char in text)


def is_cell_name(text: str) -> bool:
    return len(text) >= 2 and text[0] in LETTERS and is_row_number(text[1:])


def parse_cell(text: str) -> Cell:
    """The cell of a name for which is_cell_name() holds."""
    return (int(text[1:]), column_number(text[0]))


def area_between(first: Cell, second: Cell) -> Area:
    """The area with two opposite corners, given in any order."""
    return Area(
        min(first[0], second[0]),
        min(first[1], second[1]),
        max(first[0], second[0]),
        max(first[1], second[1]),
    )
