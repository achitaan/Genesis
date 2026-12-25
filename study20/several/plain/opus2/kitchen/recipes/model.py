"""The book and its recipes."""

from dataclasses import dataclass, field
from fractions import Fraction

from measures.amounts import Amount


@dataclass(frozen=True)
class Use:
    """An ingredient."""

    amount: Amount
    item: str


@dataclass(frozen=True)
class Part:
    """Servings of another recipe, whose name is as written."""

    servings: Fraction
    recipe_name: str


@dataclass
class Recipe:
    name: str
    serves: int | None = None
    tags: list = field(default_factory=list)
    ingredients: list = field(default_factory=list)  # of Use and Part
    steps: list = field(default_factory=list)

    @property
    def uses(self):
        return [ingredient for ingredient in self.ingredients if isinstance(ingredient, Use)]

    @property
    def parts(self):
        return [ingredient for ingredient in self.ingredients if isinstance(ingredient, Part)]


class Book:
    def __init__(self):
        self._recipes = {}  # by lower case name, in the order of the file

    def add(self, recipe):
        self._recipes[recipe.name.lower()] = recipe

    def find(self, name):
        """The recipe of this name, upper and lower case being the same, or None."""
        return self._recipes.get(name.lower())

    def recipes(self):
        return list(self._recipes.values())

    def recipes_by_name(self):
        return [recipe for _, recipe in sorted(self._recipes.items())]


@dataclass(frozen=True)
class Order:
    """A recipe wanted for a number of servings."""

    recipe: Recipe
    servings: int
