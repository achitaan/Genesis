"""The aisles file."""
from typing import List, NamedTuple

from ..errors import BadFile
from ..words import parse_name
from .lines import read_lines

OTHER = "Other"


class Aisle(NamedTuple):
    name: str
    items: List[str]  # in lower case


def load_aisles(path):
    aisles = []
    names = {OTHER.lower()}
    items = set()
    for number, line in read_lines(path):
        try:
            head, separator, tail = line.partition(":")
            name = parse_name(head.strip())
            listed = [parse_name(part.strip()).lower() for part in tail.split(",")]
            if (not separator or name.lower() in names
                    or len(set(listed)) != len(listed) or items.intersection(listed)):
                raise ValueError("wrong aisle")
        except ValueError:
            raise BadFile(path, number) from None
        names.add(name.lower())
        items.update(listed)
        aisles.append(Aisle(name, listed))
    return aisles
