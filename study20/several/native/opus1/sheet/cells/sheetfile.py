"""The contents of the cells and the file that keeps them."""

import os

from cells.positions import COLUMNS, Area, Position, format_cell, parse_cell, parse_column
from errors import FileFormatError

MOST_DECIMALS = 6


class Sheet:
    def __init__(self) -> None:
        self.contents: dict[Position, str] = {}
        self.decimals: dict[int, int] = {}

    def put(self, position: Position, content: str) -> None:
        """Replaces what is in a cell; an empty content removes the cell."""
        if content != "":
            self.contents[position] = content
        elif position in self.contents:
            del self.contents[position]

    def used_area(self) -> Area:
        """From A1 to the last row and column with a cell."""
        last_row = 1
        last_column = 0
        for row, column in self.contents.keys():
            last_row = max(last_row, row)
            last_column = max(last_column, column)
        return Area((1, 0), (last_row, last_column))

    def add_line(self, line: str) -> bool:
        """Takes a line of the file over; False if it is wrong."""
        words = line.split()
        if words[0] == "decimals" and len(words) == 3:
            return self._add_decimals(words[1], words[2])
        colon = line.find(":")
        if colon < 0:
            return False
        position = parse_cell(line[:colon].strip())
        content = line[colon + 1:].strip()
        if position is None or content == "" or position in self.contents:
            return False
        self.contents[position] = content
        return True

    def _add_decimals(self, letter: str, count: str) -> bool:
        column = parse_column(letter)
        if column < 0 or column in self.decimals:
            return False
        if count not in [str(number) for number in range(MOST_DECIMALS + 1)]:
            return False
        self.decimals[column] = int(count)
        return True


def read_sheet(path: str) -> Sheet:
    if not os.path.isfile(path):
        raise FileFormatError(path, 0)
    with open(path, encoding="utf-8") as file:
        text = file.read()
    sheet = Sheet()
    number = 0
    for raw in text.split("\n"):
        number += 1
        line = raw.strip()
        if line == "" or line.startswith("#"):
            continue
        if not sheet.add_line(line):
            raise FileFormatError(path, number)
    return sheet


def write_sheet(path: str, sheet: Sheet) -> None:
    lines: list[str] = []
    for column in sorted(sheet.decimals.keys()):
        lines.append(f"decimals {COLUMNS[column]} {sheet.decimals[column]}\n")
    for position in sorted(sheet.contents.keys()):
        lines.append(f"{format_cell(position)}: {sheet.contents[position]}\n")
    write_text(path, "".join(lines))


def write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)
