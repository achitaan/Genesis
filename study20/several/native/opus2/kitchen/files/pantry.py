"""Reads and writes the pantry."""

from amounts import Stock, add_to_stock, parse_amount_and_item, write_entry
from errors import FileError
from files.lines import read_lines, write_lines
from words import FormError


def load_pantry(path: str) -> Stock:
    """The stock of the pantry; a missing file is an empty pantry."""
    stock: Stock = {}
    try:
        lines = read_lines(path)
    except OSError:
        return stock
    for number, line in lines:
        try:
            amount, item = parse_amount_and_item(line)
        except FormError:
            raise FileError(path, number)
        add_to_stock(stock, (item, amount.kind), amount.quantity)
    return stock


def save_pantry(path: str, stock: Stock) -> None:
    """Writes all entries of which something is left."""
    left = [entry for entry in sorted(stock) if stock[entry] > 0]
    write_lines(path, [write_entry(entry, stock[entry]) for entry in left])
