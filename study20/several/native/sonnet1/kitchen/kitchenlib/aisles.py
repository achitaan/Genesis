"""The aisles of the shop."""
from kitchenlib import words
from kitchenlib.errors import file_error
from kitchenlib.source import read_lines


class Aisles:
    def __init__(self):
        self.names = []
        self.seen = set()
        self.of_item = {}


def add_line(aisles, line):
    """Add one line of the file; False if it is wrong."""
    pieces = line.split(":", 1)
    if len(pieces) != 2:
        return False
    name = pieces[0].strip()
    key = name.lower()
    if not words.is_name(name) or key == "other" or key in aisles.seen:
        return False
    for piece in pieces[1].split(","):
        item = piece.strip().lower()
        if not words.is_name(item) or item in aisles.of_item:
            return False
        aisles.of_item[item] = name
    aisles.seen.add(key)
    aisles.names.append(name)
    return True


def load_aisles(path):
    aisles = Aisles()
    for number, line in read_lines(path):
        if not add_line(aisles, line):
            raise file_error(path, number)
    return aisles
