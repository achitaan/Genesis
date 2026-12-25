"""Reading the aisles of a shop."""

from errors import FileFormError
from files.textio import read_lines
from measures.words import parse_item, parse_name

OTHER = "Other"


class Aisles:
    def __init__(self):
        self.names = []  # in the order of the file
        self._aisle_of = {}

    def add(self, name, items):
        """Add an aisle; ValueError if its name or one of its items cannot be used."""
        if name.lower() in [OTHER.lower(), *(other.lower() for other in self.names)]:
            raise ValueError(f"an aisle cannot be called {name}")
        self.names.append(name)
        for item in items:
            if item in self._aisle_of:
                raise ValueError(f"{item} is given twice")
            self._aisle_of[item] = name

    def aisle_of(self, item):
        return self._aisle_of.get(item, OTHER)


def read_aisles(path):
    aisles = Aisles()
    for number, line in read_lines(path):
        try:
            name, _, items = line.partition(":")
            aisles.add(
                parse_name(name.strip(" ")),
                [parse_item(part.strip(" ")) for part in items.split(",")],
            )
        except ValueError:
            raise FileFormError(path, number) from None
    return aisles
