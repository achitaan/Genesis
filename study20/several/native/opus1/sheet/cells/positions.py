"""Cells and areas and how they are written."""

COLUMNS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"
LAST_ROW = 999

# Row (from 1) and column (from 0), so that positions sort row by row.
Position = tuple[int, int]


def is_digits(text: str) -> bool:
    if text == "":
        return False
    for character in text:
        if character not in DIGITS:
            return False
    return True


def parse_row(text: str) -> int:
    """The number of a row, or 0 if text is none."""
    if not is_digits(text) or text[0] == "0" or len(text) > 3:
        return 0
    return int(text)


def parse_column(text: str) -> int:
    """The number of a column, or -1 if text is none."""
    if len(text) != 1:
        return -1
    return COLUMNS.find(text)


def parse_cell(text: str) -> Position | None:
    column = parse_column(text[:1])
    row = parse_row(text[1:])
    if column < 0 or row == 0:
        return None
    return (row, column)


def format_cell(position: Position) -> str:
    row, column = position
    return COLUMNS[column] + str(row)


class Area:
    """All cells between two opposite corners."""

    def __init__(self, corner: Position, opposite: Position) -> None:
        self.top = min(corner[0], opposite[0])
        self.bottom = max(corner[0], opposite[0])
        self.left = min(corner[1], opposite[1])
        self.right = max(corner[1], opposite[1])

    def rows(self) -> range:
        return range(self.top, self.bottom + 1)

    def columns(self) -> range:
        return range(self.left, self.right + 1)

    def size(self) -> int:
        return (self.bottom - self.top + 1) * (self.right - self.left + 1)

    def positions(self) -> list[Position]:
        """The cells, row by row."""
        return [(row, column) for row in self.rows() for column in self.columns()]


def parse_area(text: str) -> Area | None:
    """Reads a cell or two corners with a colon between them."""
    corners = text.split(":")
    if len(corners) > 2:
        return None
    first = parse_cell(corners[0])
    last = parse_cell(corners[-1])
    if first is None or last is None:
        return None
    return Area(first, last)
