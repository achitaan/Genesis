"""The recipe book."""

from dataclasses import dataclass, field
from fractions import Fraction

from amounts import Entry, parse_amount_item, split_number
from errors import FileError
from files.lines import read_lines
from words import parse_name, parse_tag, parse_whole, split_list


@dataclass(frozen=True)
class Use:
    """An ingredient."""

    entry: Entry
    value: Fraction


@dataclass(frozen=True)
class Part:
    """Servings of another recipe, whose name is as written."""

    name: str
    servings: Fraction

    @property
    def key(self):
        return self.name.lower()


@dataclass
class Recipe:
    name: str
    serves: int | None = None
    tags: list = field(default_factory=list)
    ingredients: list = field(default_factory=list)
    steps: list = field(default_factory=list)

    @property
    def key(self):
        return self.name.lower()

    def uses(self):
        return [line for line in self.ingredients if isinstance(line, Use)]

    def parts(self):
        return [line for line in self.ingredients if isinstance(line, Part)]


def read_book(path):
    """Returns the recipes by lower case name, in file order."""
    book = {}
    recipe = None
    start = 0
    for number, line in read_lines(path):
        try:
            if recipe is None:
                recipe, start = _begin(line, book), number
            elif line == "end":
                _finish(recipe)
                book[recipe.key] = recipe
                recipe = None
            else:
                _add_line(recipe, line)
        except ValueError:
            raise FileError(path, number) from None
    if recipe is not None:
        raise FileError(path, start)
    return book


def _begin(line, book):
    keyword, _, rest = line.partition(" ")
    if keyword != "recipe":
        raise ValueError("a recipe is expected")
    recipe = Recipe(parse_name(rest))
    if recipe.key in book:
        raise ValueError("a second recipe of this name")
    return recipe


def _finish(recipe):
    if recipe.serves is None or not recipe.ingredients:
        raise ValueError("the recipe is not complete")


def _add_line(recipe, line):
    keyword, _, rest = line.partition(" ")
    if keyword == "serves" and recipe.serves is None:
        recipe.serves = parse_whole(rest)
    elif keyword == "tags" and not recipe.tags:
        recipe.tags = [parse_tag(tag) for tag in split_list(rest)]
        if len(set(recipe.tags)) < len(recipe.tags):
            raise ValueError("a tag stands twice")
    elif keyword == "use":
        recipe.ingredients.append(Use(*parse_amount_item(rest)))
    elif keyword == "with":
        servings, name = split_number(rest)
        recipe.ingredients.append(Part(parse_name(name), servings))
    elif keyword == "step" and rest:
        recipe.steps.append(rest)
    else:
        raise ValueError("not a line of a recipe")
