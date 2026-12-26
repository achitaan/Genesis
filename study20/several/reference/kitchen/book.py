"""The recipe book: its model and the reader of its language."""

import re
from dataclasses import dataclass, field

from amounts import BadAmount, parse_entry, parse_name, parse_whole, take_number
from errors import broken
from textfiles import read_lines

TAG = re.compile(r"[a-z0-9-]+")


@dataclass
class Use:
    """An ingredient line."""
    item: str
    kind: str
    amount: object


@dataclass
class With:
    """A line that takes servings of another recipe."""
    name: str
    servings: object


@dataclass
class Recipe:
    name: str
    line: int
    serves: int = 0
    tags: list = None
    parts: list = field(default_factory=list)
    steps: list = field(default_factory=list)


class Book:
    def __init__(self):
        self.recipes = {}

    def add(self, recipe):
        self.recipes[recipe.name.lower()] = recipe

    def find(self, name):
        return self.recipes.get(name.lower())

    def in_file_order(self):
        return list(self.recipes.values())

    def by_name(self):
        return [self.recipes[key] for key in sorted(self.recipes)]


def _serves(recipe, text):
    if recipe.serves:
        raise BadAmount("serves twice")
    recipe.serves = parse_whole(text)


def _tags(recipe, text):
    tags = [tag.strip() for tag in text.split(",")]
    if recipe.tags is not None or len(set(tags)) != len(tags):
        raise BadAmount("tags twice")
    if not all(TAG.fullmatch(tag) for tag in tags):
        raise BadAmount("bad tag")
    recipe.tags = tags


def _use(recipe, text):
    (item, kind), amount = parse_entry(text)
    recipe.parts.append(Use(item, kind, amount))


def _with(recipe, text):
    servings, rest = take_number(text.split())
    recipe.parts.append(With(parse_name(" ".join(rest)), servings))


def _step(recipe, text):
    if not text:
        raise BadAmount("empty step")
    recipe.steps.append(text)


LINES = {"serves": _serves, "tags": _tags, "use": _use, "with": _with, "step": _step}


def read_book(path):
    book = Book()
    current = None
    for number, line in read_lines(path):
        keyword, _, rest = line.partition(" ")
        try:
            if current is None:
                if keyword != "recipe" or book.find(parse_name(rest)):
                    raise BadAmount(line)
                current = Recipe(rest, number)
            elif line == "end":
                if not current.serves or not current.parts:
                    raise BadAmount(line)
                book.add(current)
                current = None
            elif keyword in LINES:
                LINES[keyword](current, rest)
            else:
                raise BadAmount(line)
        except BadAmount:
            raise broken(path, number)
    if current is not None:
        raise broken(path, current.line)
    return book
