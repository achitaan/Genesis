"""The sheet file: what is in the cells, read and written."""
from sheetlib.address import LETTERS
from sheetlib.address import cell_name
from sheetlib.address import parse_cell
from sheetlib.errors import Failure


class Book:
    def __init__(self):
        self.cells = {}
        self.decimals = {}

    def column_decimals(self, column):
        return self.decimals.get(column, -1)

    def put(self, cell, content):
        """Set the content of a cell; an empty one removes it."""
        if content != "":
            self.cells[cell] = content
        elif cell in self.cells:
            del self.cells[cell]


def read_line(book, line):
    """Add one meaningful line to the book; False if it is wrong."""
    words = line.split()
    if words[0] == "decimals":
        if len(words) != 3 or len(words[1]) != 1 or words[1] not in LETTERS:
            return False
        if len(words[2]) != 1 or words[2] not in "0123456":
            return False
        column = LETTERS.index(words[1])
        if column in book.decimals:
            return False
        book.decimals[column] = int(words[2])
        return True
    pieces = line.split(":", 1)
    if len(pieces) != 2:
        return False
    cell = parse_cell(pieces[0].strip())
    content = pieces[1].strip()
    if cell == -1 or content == "" or cell in book.cells:
        return False
    book.cells[cell] = content
    return True


def load_book(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        raise Failure(3, "error " + path + ":0")
    book = Book()
    number = 0
    for raw in text.split("\n"):
        number += 1
        line = raw.strip()
        if line != "" and not line.startswith("#"):
            if not read_line(book, line):
                raise Failure(3, "error " + path + ":" + str(number))
    return book


def write_text(path, lines):
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("".join([line + "\n" for line in lines]))
    except OSError:
        raise Failure(4, "cannot write " + path)


def save_book(path, book):
    lines = []
    for column in sorted(book.decimals.keys()):
        lines.append("decimals " + LETTERS[column] + " " + str(book.decimals[column]))
    for cell in sorted(book.cells.keys()):
        lines.append(cell_name(cell) + ": " + book.cells[cell])
    write_text(path, lines)
