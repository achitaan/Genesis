"""Recipes and how they use each other."""

from fractions import Fraction

from recipes.amounts import KINDS, Amount, Ingredient, format_ingredient, format_rounded
from recipes.stock import Stock


class Part:
    """A `use` line (with an ingredient) or a `with` line (without one)."""

    def __init__(self, ingredient: Ingredient | None, servings: Fraction, recipe: str) -> None:
        self.ingredient = ingredient
        self.servings = servings
        self.recipe = recipe

    def describe(self, factor: Fraction) -> str:
        """The part as it is shown, multiplied by factor."""
        ingredient = self.ingredient
        if ingredient is None:
            return format_rounded(self.servings * factor) + " servings of " + self.recipe
        amount = Amount(ingredient.amount.kind, ingredient.amount.value * factor)
        return format_ingredient(Ingredient(amount, ingredient.item))


class Recipe:
    def __init__(self, name: str) -> None:
        self.name = name
        self.serves = 0
        self.tags: list[str] = []
        self.parts: list[Part] = []
        self.steps: list[str] = []

    def key(self) -> str:
        return self.name.lower()

    def used_recipes(self) -> list[str]:
        """The recipes of the `with` lines, as written there."""
        return [part.recipe for part in self.parts if part.ingredient is None]


class Book:
    def __init__(self) -> None:
        self.recipes: list[Recipe] = []
        self.by_key: dict[str, Recipe] = {}

    def add(self, recipe: Recipe) -> None:
        self.recipes.append(recipe)
        self.by_key[recipe.key()] = recipe

    def has(self, name: str) -> bool:
        return name.lower() in self.by_key

    def get(self, name: str) -> Recipe:
        return self.by_key[name.lower()]

    def sorted_recipes(self) -> list[Recipe]:
        return [self.by_key[key] for key in sorted(self.by_key.keys())]

    def needs_per_serving(self) -> dict[str, Stock]:
        """What one serving of each recipe needs, by lower case name.

        Recipes are worked out as soon as all those they use are; the ones
        that never get there are the bad recipes and are not in the result.
        """
        result: dict[str, Stock] = {}
        waiting = self.recipes
        progress = True
        while progress:
            progress = False
            still_waiting: list[Recipe] = []
            for recipe in waiting:
                if all(name.lower() in result for name in recipe.used_recipes()):
                    result[recipe.key()] = needs_of_one_serving(recipe, result)
                    progress = True
                else:
                    still_waiting.append(recipe)
            waiting = still_waiting
        return result

    def contains_itself(self, recipe: Recipe) -> bool:
        seen: set[str] = set()
        waiting = recipe.used_recipes()
        while waiting:
            key = waiting.pop().lower()
            if key == recipe.key():
                return True
            if key in self.by_key and key not in seen:
                seen.add(key)
                waiting.extend(self.by_key[key].used_recipes())
        return False

    def faults(self) -> list[str]:
        """The lines that `check` prints."""
        lines: list[str] = []
        for recipe in self.recipes:
            for name in recipe.used_recipes():
                if not self.has(name):
                    lines.append(f"{recipe.name}: unknown recipe {name}")
            if self.contains_itself(recipe):
                lines.append(f"{recipe.name}: contains itself")
        lines.extend(self._mixed_items())
        return lines

    def _mixed_items(self) -> list[str]:
        kinds_of: dict[str, set[str]] = {}
        for recipe in self.recipes:
            for part in recipe.parts:
                ingredient = part.ingredient
                if ingredient is not None:
                    if ingredient.item not in kinds_of:
                        kinds_of[ingredient.item] = set()
                    kinds_of[ingredient.item].add(ingredient.amount.kind)
        lines: list[str] = []
        for item in sorted(kinds_of.keys()):
            kinds = [kind for kind in KINDS if kind in kinds_of[item]]
            if len(kinds) > 1:
                lines.append(f"{item}: measured by " + " and ".join(kinds))
        return lines


def needs_of_one_serving(recipe: Recipe, known: dict[str, Stock]) -> Stock:
    total = Stock()
    for part in recipe.parts:
        if part.ingredient is None:
            total.add_times(known[part.recipe.lower()], part.servings)
        else:
            total.add(part.ingredient)
    result = Stock()
    result.add_times(total, Fraction(1, recipe.serves))
    return result
