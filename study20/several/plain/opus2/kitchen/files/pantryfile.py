"""Reading and writing the pantry."""

import os

from errors import FileFormError
from files.textio import read_lines, write_lines
from measures.amounts import parse_amount_of_item
from recipes.stock import Stock


def read_pantry(path):
    """The stock of the pantry; a file that does not exist is an empty pantry."""
    pantry = Stock()
    if not os.path.exists(path):
        return pantry
    for number, line in read_lines(path):
        try:
            amount, item = parse_amount_of_item(line)
        except ValueError:
            raise FileFormError(path, number) from None
        pantry.add(item, amount)
    return pantry


def write_pantry(path, pantry):
    write_lines(path, [f"{amount.exact()} {item}" for item, amount in pantry.items()])
