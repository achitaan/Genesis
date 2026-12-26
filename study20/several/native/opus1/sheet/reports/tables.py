"""The reports of `calc`."""

from cells.positions import COLUMNS, Area, Position, format_cell
from cells.sheetfile import Sheet
from formulas.expressions import Values
from formulas.values import NUMBER
from reports.jsontext import json_list, json_object, json_string


def shown_value(sheet: Sheet, values: Values, position: Position) -> str:
    """The value of a cell as it is shown in its column."""
    return values.get(position).shown(sheet.decimals.get(position[1]))


class CellTexts:
    """What is shown of each cell: its value or, if wanted, its content."""

    def __init__(self, sheet: Sheet, values: Values, as_contents: bool) -> None:
        self.sheet = sheet
        self.values = values
        self.as_contents = as_contents

    def text(self, position: Position) -> str:
        if self.as_contents:
            return self.sheet.contents.get(position, "")
        return shown_value(self.sheet, self.values, position)

    def is_right(self, position: Position) -> bool:
        """Whether the cell is set to the right."""
        return not self.as_contents and self.values.get(position).kind == NUMBER


def grid_report(texts: CellTexts, area: Area) -> str:
    # Row numbers are numbers, so they are set like those in cells.
    columns = [row_number_column(area, not texts.as_contents)]
    for column in area.columns():
        cells = [texts.text((row, column)) for row in area.rows()]
        width = max(1, max([len(cell) for cell in cells]))
        padded = [COLUMNS[column].ljust(width)]
        for row, cell in zip(area.rows(), cells):
            right = texts.is_right((row, column))
            padded.append(cell.rjust(width) if right else cell.ljust(width))
        columns.append(padded)
    lines: list[str] = []
    for number in range(area.bottom - area.top + 2):
        line = "  ".join([column[number] for column in columns])
        lines.append(line.rstrip(" ") + "\n")
    return "".join(lines)


def row_number_column(area: Area, right: bool) -> list[str]:
    """The numbers of the rows below an empty heading, equally wide."""
    width = len(str(area.bottom))
    numbers = [str(row) for row in area.rows()]
    padded = [number.rjust(width) if right else number.ljust(width) for number in numbers]
    return [" " * width] + padded


def csv_report(texts: CellTexts, area: Area) -> str:
    lines: list[str] = []
    for row in area.rows():
        fields = [csv_field(texts.text((row, column))) for column in area.columns()]
        lines.append(",".join(fields) + "\n")
    return "".join(lines)


def csv_field(text: str) -> str:
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def json_report(sheet: Sheet, values: Values, area: Area) -> str:
    elements: list[str] = []
    for position in area.positions():
        if position in sheet.contents:
            elements.append(json_object([
                ("cell", json_string(format_cell(position))),
                ("content", json_string(sheet.contents[position])),
                ("value", json_string(shown_value(sheet, values, position))),
            ]))
    return json_list(elements) + "\n"
