"""A sheet together with the values of its cells."""

from calculation import calculate
from calculation.values import ErrorValue, is_number, show


class Results:
    def __init__(self, sheet):
        self.sheet = sheet
        self._values = calculate(sheet.contents)

    def content(self, cell):
        """The content as written, or "" for an empty cell."""
        return self.sheet.contents.get(cell, "")

    def shown(self, cell):
        """The value as it is shown in the column of the cell."""
        return show(self._values.get(cell), self.sheet.decimals.get(cell.column))

    def is_number(self, cell):
        return is_number(self._values.get(cell))

    def errors(self):
        """Pairs of a cell and its error code, row by row."""
        return [
            (cell, value.code)
            for cell, value in sorted(self._values.items(), key=lambda pair: pair[0])
            if isinstance(value, ErrorValue)
        ]
