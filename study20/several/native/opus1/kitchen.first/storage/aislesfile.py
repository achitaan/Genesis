"""The file that says in which aisle of the shop an item is."""

from errors import FileFormatError
from recipes.words import is_name
from storage.textfile import read_lines

OTHER = "Other"


class Aisles:
    def __init__(self) -> None:
        self.names: list[str] = []
        self.aisle_of: dict[str, str] = {}

    def find(self, item: str) -> str:
        return self.aisle_of.get(item, OTHER)

    def add_line(self, text: str) -> bool:
        """Takes a line of the file over; False if it is wrong."""
        colon = text.find(":")
        if colon < 0:
            return False
        name = text[:colon].strip()
        taken = [OTHER.lower()] + [known.lower() for known in self.names]
        if not is_name(name) or name.lower() in taken:
            return False
        self.names.append(name)
        for piece in text[colon + 1:].split(","):
            item = piece.strip().lower()
            if not is_name(item) or item in self.aisle_of:
                return False
            self.aisle_of[item] = name
        return True


def read_aisles(path: str) -> Aisles:
    lines = read_lines(path)
    if lines is None:
        raise FileFormatError(path, 0)
    aisles = Aisles()
    for line in lines:
        if not aisles.add_line(line.text):
            raise FileFormatError(path, line.number)
    return aisles
