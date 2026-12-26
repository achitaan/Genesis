"""Reading a book of recipes."""

import re

from errors import FileFormError
from files.textio import read_lines
from measures.amounts import parse_amount_of_item, split_number
from measures.words import parse_name, parse_whole_number
from recipes.model import Book, Part, Recipe, Use

_TAG = re.compile("[a-z0-9-]+")


def read_book(path):
    reader = _BookReader()
    for number, line in read_lines(path):
        try:
            reader.read(number, line)
        except ValueError:
            raise FileFormError(path, number) from None
    if reader.recipe is not None:
        raise FileFormError(path, reader.start)
    return reader.book


def parse_tag(text):
    if not _TAG.fullmatch(text):
        raise ValueError(f"{text!r} is not a tag")
    return text


class _BookReader:
    """Takes the lines of a book one by one; ValueError if one is wrong."""

    def __init__(self):
        self.book = Book()
        self.recipe = None  # the one that has not ended yet
        self.start = 0  # its line

    def read(self, number, line):
        keyword, _, text = line.partition(" ")
        if self.recipe is None:
            _expect(keyword == "recipe", "a recipe must begin here")
            self._begin(number, text)
        elif line == "end":
            self._end()
        else:
            _expect(keyword in _RECIPE_LINES, f"unknown keyword {keyword}")
            _RECIPE_LINES[keyword](self.recipe, text)

    def _begin(self, number, text):
        name = parse_name(text)
        _expect(self.book.find(name) is None, "the name is used already")
        self.recipe, self.start = Recipe(name), number

    def _end(self):
        _expect(self.recipe.serves is not None and self.recipe.ingredients, "the recipe is not complete")
        self.book.add(self.recipe)
        self.recipe = None


def _read_serves(recipe, text):
    _expect(recipe.serves is None, "serves is given twice")
    recipe.serves = parse_whole_number(text)


def _read_tags(recipe, text):
    _expect(not recipe.tags, "tags are given twice")
    tags = [parse_tag(part.strip(" ")) for part in text.split(",")]
    _expect(len(set(tags)) == len(tags), "a tag is given twice")
    recipe.tags = tags


def _read_use(recipe, text):
    recipe.ingredients.append(Use(*parse_amount_of_item(text)))


def _read_with(recipe, text):
    servings, name = split_number(text)
    recipe.ingredients.append(Part(servings, parse_name(name)))


def _read_step(recipe, text):
    _expect(text, "the step is empty")
    recipe.steps.append(text)


_RECIPE_LINES = {
    "serves": _read_serves,
    "tags": _read_tags,
    "use": _read_use,
    "with": _read_with,
    "step": _read_step,
}


def _expect(condition, problem):
    if not condition:
        raise ValueError(problem)
