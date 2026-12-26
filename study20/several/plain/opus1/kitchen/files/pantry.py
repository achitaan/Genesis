"""The pantry file."""

import os

from amounts import Stock, format_exact, parse_amount_item
from errors import FileError
from files.lines import read_lines, write_lines


def read_pantry(path):
    """Returns the Stock in the file; without a file it is empty."""
    stock = Stock()
    if not os.path.exists(path):
        return stock
    for number, line in read_lines(path):
        try:
            entry, value = parse_amount_item(line)
        except ValueError:
            raise FileError(path, number) from None
        stock.add(entry, value)
    return stock


def write_pantry(path, stock):
    write_lines(path, [format_exact(entry, value) for entry, value in stock.entries()])
