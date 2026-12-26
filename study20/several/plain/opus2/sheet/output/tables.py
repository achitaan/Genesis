"""The formats of `calc`; each gives the lines of an area of a sheet."""

import json

from formula.calculator import Calculator
from formula.values import is_number
from output.numbers import show_value
from workbook.address import Cell, column_letter


def grid_lines(sheet, area, formulas):
    shown = _Shown(sheet, area, formulas)
    columns = [_grid_column("", [(str(row), not formulas) for row in area.rows])]
    for column in area.columns:
        entries = [(shown.text(Cell(row, column)), shown.is_number(Cell(row, column))) for row in area.rows]
        columns.append(_grid_column(column_letter(column), entries))
    return ["  ".join(line).rstrip(" ") for line in zip(*columns)]


def _grid_column(heading, entries):
    """The heading and the entries, pairs of a text and whether it goes to the right."""
    width = max(len(heading), *(len(text) for text, _ in entries))
    return [heading.ljust(width)] + [text.rjust(width) if right else text.ljust(width) for text, right in entries]


def csv_lines(sheet, area, formulas):
    shown = _Shown(sheet, area, formulas)
    return [",".join(_csv_field(shown.text(Cell(row, column))) for column in area.columns) for row in area.rows]


def _csv_field(text):
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def json_lines(sheet, area, formulas):
    """`formulas` changes nothing here: contents and values are always given."""
    shown = _Shown(sheet, area, formulas=False)
    cells = [
        {"cell": str(cell), "content": sheet.contents[cell], "value": shown.text(cell)}
        for cell in area.cells()
        if cell in sheet.contents
    ]
    return json.dumps(cells, indent=2, ensure_ascii=False).split("\n")


FORMATTERS = {"grid": grid_lines, "csv": csv_lines, "json": json_lines}


class _Shown:
    """What is shown for the cells of an area: their contents or their values."""

    def __init__(self, sheet, area, formulas):
        self._sheet = sheet
        self._values = None if formulas else Calculator(sheet).values(list(area.cells()))

    def text(self, cell):
        if self._values is None:
            return self._sheet.contents.get(cell, "")
        return show_value(self._values[cell], self._sheet.decimals.get(cell.column))

    def is_number(self, cell):
        return self._values is not None and is_number(self._values[cell])
