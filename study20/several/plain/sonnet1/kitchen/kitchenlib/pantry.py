"""Reading and writing the pantry file."""
import os

from . import stock
from .amounts import BASE_UNITS, COUNT, UNITS, split_amount
from .errors import FileError, NotPossible
from .parsing.lines import read_lines
from .text import is_name, key


def read_pantry(path):
    """The stock in the file; empty if there is no such file."""
    result = stock.new_stock()
    for number, line in read_lines(path, missing_ok=True):
        amount = split_amount(line.split(" "))
        if amount is None or not is_name(" ".join(amount[2])):
            raise FileError(path, number)
        kind, value, words = amount
        result[key(" ".join(words)), kind] += value
    return result


def can_be_stored(item, kind):
    """A count of an item starting with a unit would be read back wrongly."""
    return kind != COUNT or item.split(" ")[0] not in UNITS


def write_pantry(path, content):
    lines = []
    for item, kind, value in stock.entries(content):
        words = [str(value), BASE_UNITS[kind], item]
        lines.append(" ".join(word for word in words if word) + "\n")
    write_text(path, "".join(lines))


def write_text(path, text):
    """Write a file, making missing folders."""
    try:
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    except OSError as error:
        raise NotPossible("cannot write %s: %s" % (path, error.strerror))
