"""The text form of a sheet."""

import re

from errors import SheetFileError
from textio import WHITE_SPACE, read_text, write_lines
from workbook.address import Cell, column_letter, column_number
from workbook.sheet import Sheet

_DECIMALS = re.compile(r"decimals[ \t\r\f\v]+([A-Z])[ \t\r\f\v]+([0-6])")


def read_sheet(path):
    try:
        text = read_text(path)
    except OSError:
        raise SheetFileError(path, 0) from None
    sheet = Sheet()
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip(WHITE_SPACE)
        if line and not line.startswith("#") and not _read_line(sheet, line):
            raise SheetFileError(path, number)
    return sheet


def _read_line(sheet, line):
    """Add what the line says to the sheet; False if the line is wrong."""
    if match := _DECIMALS.fullmatch(line):
        column = column_number(match[1])
        if column in sheet.decimals:
            return False
        sheet.decimals[column] = int(match[2])
        return True
    name, _, content = line.partition(":")
    cell = Cell.parse(name.rstrip(WHITE_SPACE))
    content = content.lstrip(WHITE_SPACE)
    if cell is None or not content or cell in sheet.contents:
        return False
    sheet.put(cell, content)
    return True


def write_sheet(path, sheet):
    lines = [f"decimals {column_letter(column)} {count}" for column, count in sorted(sheet.decimals.items())]
    lines += [f"{cell}: {sheet.contents[cell]}" for cell in sheet.cells_in_order()]
    write_lines(path, lines)
