"""The contents of a sheet in memory."""

from workbook.address import Cell


class Sheet:
    def __init__(self):
        self.contents = {}  # Cell -> content as written, never empty
        self.decimals = {}  # column number -> number of decimals shown

    def put(self, cell, content):
        """Set the content of a cell; an empty content removes the cell."""
        if content:
            self.contents[cell] = content
        else:
            self.contents.pop(cell, None)

    def cells_in_order(self):
        return sorted(self.contents)

    def last_corner(self):
        """The cell in the last row and the last column that are in use."""
        return Cell(
            max((cell.row for cell in self.contents), default=1),
            max((cell.column for cell in self.contents), default=1),
        )
