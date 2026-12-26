"""The result of calc in its formats."""
import json

from sheetlib import values
from sheetlib.address import LETTERS
from sheetlib.address import cell_id
from sheetlib.address import cell_name
from sheetlib.address import column_of


class Entry:
    """A field of a table: its text and whether it is set to the right."""

    def __init__(self, text, right):
        self.text = text
        self.right = right


def shown_value(evaluator, cell):
    decimals = evaluator.book.column_decimals(column_of(cell))
    return values.shown(evaluator.value_of(cell), decimals)


def entry(evaluator, cell, formulas):
    if formulas:
        return Entry(evaluator.book.cells.get(cell, ""), False)
    return Entry(shown_value(evaluator, cell), evaluator.value_of(cell).kind == values.NUMBER)


def rows_of(evaluator, area, formulas):
    rows = []
    for row in range(area.top, area.bottom + 1):
        rows.append([entry(evaluator, cell_id(column, row), formulas)
                     for column in range(area.left, area.right + 1)])
    return rows


def grid_lines(evaluator, area, formulas):
    table = [[Entry("", False)] + [Entry(LETTERS[column], False)
                                   for column in range(area.left, area.right + 1)]]
    row_number = area.top
    for row in rows_of(evaluator, area, formulas):
        table.append([Entry(str(row_number), not formulas)] + row)
        row_number += 1
    widths = [max([len(row[column].text) for row in table]) for column in range(area.width() + 1)]
    lines = []
    for row in table:
        cells = []
        for column in range(len(widths)):
            item = row[column]
            if item.right:
                cells.append(item.text.rjust(widths[column]))
            else:
                cells.append(item.text.ljust(widths[column]))
        lines.append("  ".join(cells).rstrip(" "))
    return lines


def csv_field(text):
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def csv_lines(evaluator, area, formulas):
    return [",".join([csv_field(item.text) for item in row])
            for row in rows_of(evaluator, area, formulas)]


def json_lines(evaluator, area):
    entries = []
    for cell in evaluator.cells_in(area):
        entries.append({"cell": cell_name(cell), "content": evaluator.book.cells[cell],
                        "value": shown_value(evaluator, cell)})
    return [json.dumps(entries, indent=2, ensure_ascii=False)]
