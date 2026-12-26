"""The aisles of the shop."""

from errors import FileError
from files.lines import read_lines
from words import parse_name, split_list

OTHER = "Other"


class Aisles:
    """The aisles in file order and the items that stand in them."""

    def __init__(self):
        self.names = []
        self._aisle_of = {}

    def add(self, name, items):
        known = [other.lower() for other in [OTHER, *self.names]]
        if name.lower() in known:
            raise ValueError("the aisle exists")
        self.names.append(name)
        for item in items:
            if item.lower() in self._aisle_of:
                raise ValueError("the item has an aisle")
            self._aisle_of[item.lower()] = name

    def aisle_of(self, item):
        return self._aisle_of.get(item, OTHER)


def read_aisles(path):
    aisles = Aisles()
    for number, line in read_lines(path):
        try:
            name, colon, items = line.partition(":")
            if not colon:
                raise ValueError("no colon")
            aisles.add(parse_name(name), [parse_name(item) for item in split_list(items)])
        except ValueError:
            raise FileError(path, number) from None
    return aisles
