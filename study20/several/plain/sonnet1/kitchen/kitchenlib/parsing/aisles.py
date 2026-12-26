"""The aisles file."""
from ..errors import FileError
from ..model import Aisle
from ..text import is_name, key
from .lines import read_lines


def read_aisles(path):
    aisles = []
    names = {"other"}
    items = set()
    for number, line in read_lines(path):
        name, colon, rest = line.partition(":")
        name = name.strip()
        listed = [item.strip() for item in rest.split(",")]
        if not (colon and is_name(name) and key(name) not in names
                and all(is_name(item) for item in listed)):
            raise FileError(path, number)
        names.add(key(name))
        for item in map(key, listed):
            if item in items:
                raise FileError(path, number)
            items.add(item)
        aisles.append(Aisle(name, [key(item) for item in listed]))
    return aisles
