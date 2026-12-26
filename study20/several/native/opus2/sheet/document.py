"""The sheet as it stands in its file: contents of cells and decimals lines."""

from errors import FileError
from places import (
    DIGITS,
    LETTERS,
    Area,
    Cell,
    cell_name,
    column_letter,
    column_number,
    is_cell_name,
    parse_cell,
)

MOST_DECIMALS = 6


class Document:
    def __init__(self) -> None:
        self.contents: dict[Cell, str] = {}
        self.decimals: dict[int, int] = {}  # column -> number of decimals

    def cells(self) -> list[Cell]:
        """The cells with a content, row by row."""
        return sorted(self.contents)

    def used_area(self) -> Area:
        """From A1 to the last row and column with a content."""
        bottom = 1
        right = 1
        for row, column in self.contents:
            bottom = max(bottom, row)
            right = max(right, column)
        return Area(1, 1, bottom, right)

    def put(self, cell: Cell, content: str) -> None:
        """Sets the content of a cell; an empty content removes the cell."""
        if content:
            self.contents[cell] = content
        elif cell in self.contents:
            del self.contents[cell]


def _read_cell_line(line: str, document: Document) -> bool:
    """Takes in a line `CELL: CONTENT`; False if the line is wrong."""
    name, colon, rest = line.partition(":")
    name = name.strip()
    content = rest.strip()
    if not colon or not content or not is_cell_name(name):
        return False
    cell = parse_cell(name)
    if cell in document.contents:
        return False
    document.contents[cell] = content
    return True


def _read_decimals_line(words: list[str], document: Document) -> bool:
    """Takes in a line `decimals COLUMN N`; False if the line is wrong."""
    if len(words) != 3 or len(words[1]) != 1 or len(words[2]) != 1:
        return False
    if words[1] not in LETTERS or words[2] not in DIGITS:
        return False
    column = column_number(words[1])
    decimals = int(words[2])
    if decimals > MOST_DECIMALS or column in document.decimals:
        return False
    document.decimals[column] = decimals
    return True


def _read_line(line: str, document: Document) -> bool:
    words = line.split()
    if words[0] == "decimals":
        return _read_decimals_line(words, document)
    return _read_cell_line(line, document)


def load_document(path: str) -> Document:
    try:
        with open(path, encoding="utf-8") as file:
            text = file.read()
    except OSError:
        raise FileError(path, 0)
    document = Document()
    for number, raw_line in enumerate(text.split("\n"), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if not _read_line(line, document):
            raise FileError(path, number)
    return document


def save_document(path: str, document: Document) -> None:
    lines: list[str] = []
    for column in sorted(document.decimals):
        lines.append(f"decimals {column_letter(column)} {document.decimals[column]}\n")
    for cell in document.cells():
        lines.append(f"{cell_name(cell)}: {document.contents[cell]}\n")
    with open(path, "w", encoding="utf-8") as file:
        file.write("".join(lines))
