"""The pantry file."""
import os

from ..amounts import format_exact, new_totals, parse_ingredient
from ..errors import BadFile
from .lines import read_lines


def load_pantry(path):
    """Mapping entry -> quantity."""
    pantry = new_totals()
    for number, line in read_lines(path, missing_is_empty=True):
        try:
            ingredient = parse_ingredient(line)
        except ValueError:
            raise BadFile(path, number) from None
        pantry[ingredient.entry] += ingredient.amount.quantity
    return pantry


def save_pantry(path, pantry):
    text = "".join(format_exact(entry, quantity) + "\n"
                   for entry, quantity in sorted(pantry.items()) if quantity > 0)
    write_text(path, text)


def write_text(path, text):
    """Write a file, making missing folders."""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8", errors="surrogateescape") as stream:
        stream.write(text)
