"""The file that says what is in the pantry."""

from errors import FileFormatError
from recipes.amounts import format_exact, parse_ingredient
from recipes.stock import Stock
from storage.textfile import read_lines, write_text


def read_pantry(path: str) -> Stock:
    """The pantry; it is empty if the file does not exist."""
    pantry = Stock()
    lines = read_lines(path)
    if lines is None:
        return pantry
    for line in lines:
        ingredient = parse_ingredient(line.text)
        if ingredient is None:
            raise FileFormatError(path, line.number)
        pantry.add(ingredient)
    return pantry


def write_pantry(path: str, pantry: Stock) -> None:
    lines = [format_exact(entry) + "\n" for entry in pantry.entries()]
    write_text(path, "".join(lines))
