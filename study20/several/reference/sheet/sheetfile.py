"""The sheet itself and the file it is kept in."""

import re

from errors import BROKEN_FILE, Stop
from refs import COLUMNS, Area, Cell, parse_cell

CELL_LINE = re.compile(r"([A-Z][0-9]+)\s*:\s*(.+)")
DECIMALS_LINE = re.compile(r"decimals\s+([A-Z])\s+([0-6])")


class Sheet:
    def __init__(self):
        self.cells = {}      # Cell -> content
        self.decimals = {}   # column number -> digits

    def put(self, cell, content):
        if content:
            self.cells[cell] = content
        else:
            self.cells.pop(cell, None)

    def used_area(self):
        rows = [cell.row for cell in self.cells] or [1]
        columns = [cell.column for cell in self.cells] or [0]
        return Area(Cell(1, 0), Cell(max(rows), max(columns)))


def _read_line(sheet, line):
    """Take one line into the sheet; returns False if it is wrong."""
    match = CELL_LINE.fullmatch(line)
    if match:
        cell = parse_cell(match.group(1))
        if cell is None or cell in sheet.cells:
            return False
        sheet.cells[cell] = match.group(2)
        return True
    match = DECIMALS_LINE.fullmatch(line)
    if match:
        column = COLUMNS.index(match.group(1))
        if column in sheet.decimals:
            return False
        sheet.decimals[column] = int(match.group(2))
        return True
    return False


def load(path):
    try:
        with open(path, encoding="ascii") as handle:
            lines = handle.read().split("\n")
    except OSError:
        raise Stop(BROKEN_FILE, [f"error {path}:0"])
    sheet = Sheet()
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if line and not line.startswith("#") and not _read_line(sheet, line):
            raise Stop(BROKEN_FILE, [f"error {path}:{number}"])
    return sheet


def save(sheet, path):
    lines = [f"decimals {COLUMNS[c]} {sheet.decimals[c]}" for c in sorted(sheet.decimals)]
    lines += [f"{cell}: {sheet.cells[cell]}" for cell in sorted(sheet.cells)]
    with open(path, "w", encoding="ascii", newline="\n") as handle:
        handle.write("".join(line + "\n" for line in lines))
