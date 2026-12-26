"""The three formats of calc, and the line of get."""
import json

from .refs import COLUMNS, cell_name
from .values import is_number, show


class View:
    """A sheet together with its values, as shown."""

    def __init__(self, sheet, values):
        self.sheet = sheet
        self.values = values

    def text(self, cell):
        return show(self.values.get(cell), self.sheet.decimals.get(cell[1]))

    def entry(self, cell, formulas):
        if formulas:
            return self.sheet.contents.get(cell, "")
        return self.text(cell)

    def line(self, cell):
        if cell not in self.sheet.contents:
            return "%s empty" % cell_name(cell)
        return "%s = %s" % (cell_name(cell), self.text(cell))


def grid(view, area, formulas):
    rows = [[("", False)] + [(COLUMNS[c], False) for c in area.columns]]
    for row in area.rows:
        entries = [(str(row), not formulas)]
        for column in area.columns:
            cell = row, column
            right = not formulas and is_number(view.values.get(cell))
            entries.append((view.entry(cell, formulas), right))
        rows.append(entries)
    widths = [max(len(text) for text, _ in column) for column in zip(*rows)]
    lines = []
    for entries in rows:
        padded = [text.rjust(width) if right else text.ljust(width)
                  for (text, right), width in zip(entries, widths)]
        lines.append("  ".join(padded).rstrip(" ") + "\n")
    return "".join(lines)


def _field(text):
    if "," in text or '"' in text:
        return '"%s"' % text.replace('"', '""')
    return text


def csv(view, area, formulas):
    return "".join(
        ",".join(_field(view.entry((row, column), formulas))
                 for column in area.columns) + "\n"
        for row in area.rows)


def as_json(view, area, formulas):
    cells = [{"cell": cell_name(c), "content": view.sheet.contents[c],
              "value": view.text(c)}
             for c in area.occupied(view.sheet.contents)]
    return json.dumps(cells, indent=2, ensure_ascii=False) + "\n"


FORMATS = {"grid": grid, "csv": csv, "json": as_json}
