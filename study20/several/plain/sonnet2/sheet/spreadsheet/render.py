"""The output formats of calc and the lines of get."""
import json
from fractions import Fraction

from .refs import LETTERS
from .values import show


class View:
    """A sheet together with its values, as it is to be shown."""

    def __init__(self, sheet, values, formulas=False):
        self.sheet = sheet
        self.values = values
        self.formulas = formulas

    def value_text(self, cell):
        return show(self.values.get(cell), self.sheet.decimals.get(cell.column))

    def entry(self, cell):
        """The text of a cell in grid and csv, and whether it is a number."""
        if self.formulas:
            return self.sheet.contents.get(cell, ""), False
        return self.value_text(cell), isinstance(self.values.get(cell), Fraction)

    def get_line(self, cell):
        if cell not in self.sheet.contents:
            return f"{cell.name} empty"
        return f"{cell.name} = {self.value_text(cell)}"


def grid(view, area):
    header = [("", False)] + [(LETTERS[column], False) for column in area.columns]
    rows = []
    for row in area.rows:
        number = (str(row), not view.formulas)
        rows.append([number] + [view.entry(area.top_left._replace(row=row, column=column))
                                for column in area.columns])
    widths = [max(len(line[i][0]) for line in [header] + rows)
              for i in range(len(header))]
    lines = []
    for line in [header] + rows:
        fields = [text.rjust(width) if right else text.ljust(width)
                  for (text, right), width in zip(line, widths)]
        lines.append("  ".join(fields).rstrip(" "))
    return "".join(line + "\n" for line in lines)


def _csv_field(text):
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def csv(view, area):
    lines = []
    for row in area.rows:
        fields = (view.entry(area.top_left._replace(row=row, column=column))[0]
                  for column in area.columns)
        lines.append(",".join(map(_csv_field, fields)) + "\n")
    return "".join(lines)


def json_list(view, area):
    cells = [
        {"cell": cell.name, "content": view.sheet.contents[cell],
         "value": view.value_text(cell)}
        for cell in area.cells() if cell in view.sheet.contents
    ]
    return json.dumps(cells, indent=2, ensure_ascii=False) + "\n"


FORMATS = {"grid": grid, "csv": csv, "json": json_list}
