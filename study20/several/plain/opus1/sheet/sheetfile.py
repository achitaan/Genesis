"""The sheet as it is written in its file."""

import re
from dataclasses import dataclass, field

from addresses import COLUMNS, Cell
from errors import FileError

WHITE_SPACE = " \t\r\f\v"
CELL_LINE = re.compile(r"([A-Z][0-9]+)\s*:\s*(.+)", re.ASCII | re.DOTALL)
DECIMALS_LINE = re.compile(r"decimals\s+([A-Z])\s+([0-6])", re.ASCII)


@dataclass
class Sheet:
    contents: dict = field(default_factory=dict)  # Cell -> content as written
    decimals: dict = field(default_factory=dict)  # column -> number of decimals

    def put(self, cell, content):
        """Sets the content of a cell; an empty one removes the cell."""
        if content:
            self.contents[cell] = content
        else:
            self.contents.pop(cell, None)


def read_text(path):
    with open(path, "rb") as file:
        return file.read().decode("utf-8", "surrogateescape")


def write_text(path, text):
    with open(path, "wb") as file:
        file.write(text.encode("utf-8", "surrogateescape"))


def read_sheet(path):
    """Returns the Sheet in a file; raises FileError."""
    try:
        text = read_text(path)
    except OSError:
        raise FileError(path, 0) from None
    sheet = Sheet()
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip(WHITE_SPACE)
        if not line or line.startswith("#"):
            continue
        try:
            _read_line(sheet, line)
        except ValueError:
            raise FileError(path, number) from None
    return sheet


def _read_line(sheet, line):
    match = DECIMALS_LINE.fullmatch(line)
    if match:
        key, value, known = COLUMNS.index(match[1]), int(match[2]), sheet.decimals
    else:
        match = CELL_LINE.fullmatch(line)
        if not match:
            raise ValueError(f"wrong form: {line!r}")
        key, value, known = Cell.parse(match[1]), match[2], sheet.contents
    if key in known:
        raise ValueError(f"given twice: {line!r}")
    known[key] = value


def write_sheet(path, sheet):
    lines = [
        f"decimals {COLUMNS[column]} {count}"
        for column, count in sorted(sheet.decimals.items())
    ]
    lines += [f"{cell}: {content}" for cell, content in sorted(sheet.contents.items())]
    write_text(path, "".join(line + "\n" for line in lines))
