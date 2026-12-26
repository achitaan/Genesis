"""The book of recipes."""
from dataclasses import dataclass, field
from fractions import Fraction
from typing import List, NamedTuple, Optional

from ..amounts import Ingredient, parse_ingredient
from ..errors import BadFile
from ..words import parse_name, parse_tag, parse_whole, split_number
from .lines import read_lines


class Portion(NamedTuple):
    """A `with` line: servings of another recipe."""
    servings: Fraction
    name: str  # as written

    @property
    def key(self):
        return self.name.lower()


@dataclass
class Recipe:
    name: str
    line: int
    serves: Optional[int] = None
    tags: Optional[List[str]] = None
    ingredients: list = field(default_factory=list)  # Ingredient or Portion
    steps: List[str] = field(default_factory=list)

    @property
    def key(self):
        return self.name.lower()

    @property
    def uses(self):
        return [i for i in self.ingredients if isinstance(i, Ingredient)]

    @property
    def portions(self):
        return [i for i in self.ingredients if isinstance(i, Portion)]


def _require(condition):
    if not condition:
        raise ValueError("wrong line")


def _add_line(recipe, keyword, rest):
    """Add one line between `recipe` and `end` to the recipe."""
    if keyword == "serves":
        _require(recipe.serves is None)
        recipe.serves = parse_whole(rest)
    elif keyword == "tags":
        _require(recipe.tags is None)
        tags = [parse_tag(part.strip()) for part in rest.split(",")]
        _require(len(set(tags)) == len(tags))
        recipe.tags = tags
    elif keyword == "use":
        recipe.ingredients.append(parse_ingredient(rest))
    elif keyword == "with":
        servings, words = split_number(rest.split())
        recipe.ingredients.append(Portion(servings, parse_name(" ".join(words))))
    elif keyword == "step":
        _require(rest)
        recipe.steps.append(rest)
    else:
        raise ValueError("unknown keyword")


def load_book(path):
    """The recipes by lower case name, in the order of the file."""
    recipes = {}
    current = None
    for number, line in read_lines(path):
        keyword, _, rest = line.partition(" ")
        try:
            if current is None:
                _require(keyword == "recipe")
                current = Recipe(parse_name(rest), number)
                _require(current.key not in recipes)
            elif line == "end":
                _require(current.serves is not None and current.ingredients)
                if current.tags is None:
                    current.tags = []
                recipes[current.key] = current
                current = None
            else:
                _add_line(current, keyword, rest)
        except ValueError:
            raise BadFile(path, number) from None
    if current is not None:
        raise BadFile(path, current.line)
    return recipes
