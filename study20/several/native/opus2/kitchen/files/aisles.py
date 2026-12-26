"""Reads the aisles of the shop."""

from errors import FileError
from files.lines import read_lines
from words import FormError, parse_name

OTHER = "Other"


class Aisles:
    def __init__(self) -> None:
        self.names: list[str] = []  # in the order of the file
        self.aisle_of: dict[str, str] = {}  # item in lower case -> aisle

    def find(self, item: str) -> str:
        return self.aisle_of.get(item, OTHER)

    def all_names(self) -> list[str]:
        """The aisles in the order of a shopping list."""
        return self.names + [OTHER]


def _read_line(aisles: Aisles, line: str) -> None:
    start, colon, rest = line.partition(":")
    if not colon:
        raise FormError("no colon")
    aisle = parse_name(start.strip())
    used_names = [name.lower() for name in aisles.all_names()]
    if aisle.lower() in used_names:
        raise FormError("an aisle given twice")
    aisles.names.append(aisle)
    for part in rest.split(","):
        item = parse_name(part.strip()).lower()
        if item in aisles.aisle_of:
            raise FormError("an item given twice")
        aisles.aisle_of[item] = aisle


def load_aisles(path: str) -> Aisles:
    try:
        lines = read_lines(path)
    except OSError:
        raise FileError(path, 0)
    aisles = Aisles()
    for number, line in lines:
        try:
            _read_line(aisles, line)
        except FormError:
            raise FileError(path, number)
    return aisles
