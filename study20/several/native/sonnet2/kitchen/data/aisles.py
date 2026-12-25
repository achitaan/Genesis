"""The aisles file."""
from data.files import FileProblem, read_lines
from data.words import is_name


class Aisle:
    def __init__(self, name: str, items: list[str]):
        self.name = name
        self.items = items


def load_aisles(path: str) -> list[Aisle]:
    aisles: list[Aisle] = []
    names: set[str] = {"other"}
    placed: set[str] = set()
    for line in read_lines(path):
        colon = line.text.find(":")
        if colon < 0:
            raise FileProblem(path, line.number)
        name = line.text[:colon].strip()
        if not is_name(name) or name.lower() in names:
            raise FileProblem(path, line.number)
        names.add(name.lower())
        items: list[str] = []
        for part in line.text[colon + 1:].split(","):
            item = part.strip().lower()
            if not is_name(item) or item in placed:
                raise FileProblem(path, line.number)
            placed.add(item)
            items.append(item)
        aisles.append(Aisle(name, items))
    return aisles
