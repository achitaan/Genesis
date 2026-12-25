"""The text file that holds a spreadsheet."""
from address import COLUMNS, column_number, cell_of_key, is_cell, is_column, parse_cell


class FileProblem(Exception):
    """The file is missing (line 0) or has a wrong line."""

    def __init__(self, line: int):
        super().__init__("problem in line " + str(line))
        self.line = line


class Document:
    """Contents by cell key, and decimals by column number."""

    def __init__(self):
        self.cells: dict[int, str] = {}
        self.decimals: dict[int, int] = {}

    def decimals_of(self, column: int) -> int:
        return self.decimals.get(column, -1)

    def put(self, key: int, content: str) -> None:
        """Sets the content of a cell; an empty content removes it."""
        if content != "":
            self.cells[key] = content
        elif key in self.cells:
            del self.cells[key]

    def text(self) -> str:
        lines: list[str] = []
        for column in sorted(self.decimals.keys()):
            lines.append("decimals " + COLUMNS[column - 1] + " " + str(self.decimals[column]))
        for key in sorted(self.cells.keys()):
            lines.append(cell_of_key(key).name() + ": " + self.cells[key])
        return "".join([line + "\n" for line in lines])


def add_line(document: Document, line: str) -> bool:
    """Takes one stripped line into the document; False if it is wrong."""
    words = line.split()
    if words[0] == "decimals":
        if len(words) != 3 or not is_column(words[1]):
            return False
        if len(words[2]) != 1 or words[2] not in "0123456":
            return False
        column = column_number(words[1])
        if column in document.decimals:
            return False
        document.decimals[column] = int(words[2])
        return True
    colon = line.find(":")
    if colon < 0:
        return False
    name = line[:colon].strip()
    content = line[colon + 1:].strip()
    if not is_cell(name) or content == "":
        return False
    key = parse_cell(name).key()
    if key in document.cells:
        return False
    document.cells[key] = content
    return True


def load(path: str) -> Document:
    try:
        with open(path, "r", encoding="utf-8", errors="surrogateescape") as handle:
            text = handle.read()
    except OSError:
        raise FileProblem(0)
    document = Document()
    number = 0
    for raw in text.split("\n"):
        number += 1
        line = raw.strip()
        if line == "" or line.startswith("#"):
            continue
        if not add_line(document, line):
            raise FileProblem(number)
    return document


def write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", errors="surrogateescape") as handle:
        handle.write(text)
