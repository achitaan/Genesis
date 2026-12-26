"""Cell addresses and rectangular areas."""

COLUMNS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"
MAX_COLUMN = 26
MAX_ROW = 999


class Cell:
    """A position: column 1..26, row 1..999."""

    def __init__(self, column: int, row: int):
        self.column = column
        self.row = row

    def key(self) -> int:
        """A number that sorts cells by row and then column."""
        return self.row * 100 + self.column

    def name(self) -> str:
        return COLUMNS[self.column - 1] + str(self.row)


def cell_of_key(key: int) -> Cell:
    return Cell(key % 100, key // 100)


class Area:
    """A rectangle of cells, given by its least and greatest corner."""

    def __init__(self, first: Cell, second: Cell):
        self.left = min(first.column, second.column)
        self.right = max(first.column, second.column)
        self.top = min(first.row, second.row)
        self.bottom = max(first.row, second.row)

    def size(self) -> int:
        return (self.right - self.left + 1) * (self.bottom - self.top + 1)

    def contains(self, column: int, row: int) -> bool:
        return self.left <= column <= self.right and self.top <= row <= self.bottom

    def keys(self) -> list[int]:
        """The keys of all cells, row by row."""
        result: list[int] = []
        for row in range(self.top, self.bottom + 1):
            for column in range(self.left, self.right + 1):
                result.append(row * 100 + column)
        return result


def is_column(letter: str) -> bool:
    return len(letter) == 1 and letter in COLUMNS


def column_number(letter: str) -> int:
    return COLUMNS.index(letter) + 1


def is_row(text: str) -> bool:
    if len(text) < 1 or len(text) > 3 or text[0] == "0":
        return False
    for char in text:
        if char not in DIGITS:
            return False
    return True


def is_cell(text: str) -> bool:
    return len(text) >= 2 and is_column(text[0]) and is_row(text[1:])


def parse_cell(text: str) -> Cell:
    """The cell named by a text for which is_cell holds."""
    return Cell(column_number(text[0]), int(text[1:]))


def is_area(text: str) -> bool:
    parts = text.split(":")
    if len(parts) > 2:
        return False
    for part in parts:
        if not is_cell(part):
            return False
    return True


def parse_area(text: str) -> Area:
    """The area named by a text for which is_area holds."""
    parts = text.split(":")
    return Area(parse_cell(parts[0]), parse_cell(parts[len(parts) - 1]))
