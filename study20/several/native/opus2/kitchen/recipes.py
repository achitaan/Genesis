"""The recipes of a book, and what they lead to through their `with` lines."""

from fractions import Fraction

from amounts import Amount, Stock, add_to_stock


class Ingredient:
    """A `use` line, or a `with` line if `amount` is None."""

    def __init__(self, amount: Amount | None, servings: Fraction, name: str) -> None:
        self.amount = amount
        self.servings = servings  # of the other recipe, for a `with` line
        self.name = name  # the item, or the other recipe as written


class Recipe:
    def __init__(self, name: str, line: int) -> None:
        self.name = name
        self.line = line
        self.servings = 0  # until the `serves` line is read
        self.tags: list[str] = []
        self.ingredients: list[Ingredient] = []
        self.steps: list[str] = []

    def key(self) -> str:
        """The name for comparing."""
        return self.name.lower()

    def parts(self) -> list[str]:
        """The names of the recipes in its `with` lines."""
        return [other.name for other in self.ingredients if other.amount is None]


class Portion:
    """A recipe for a number of servings."""

    def __init__(self, recipe: Recipe, servings: int) -> None:
        self.recipe = recipe
        self.servings = servings


class Book:
    def __init__(self) -> None:
        self.recipes: list[Recipe] = []  # in the order of the file
        self._by_key: dict[str, Recipe] = {}
        self._circular: dict[str, bool] = {}  # answers already found
        self._totals: dict[str, Stock] = {}  # for one serving

    def add(self, recipe: Recipe) -> None:
        self.recipes.append(recipe)
        self._by_key[recipe.key()] = recipe

    def find(self, name: str) -> Recipe | None:
        return self._by_key.get(name.lower())

    def sorted_recipes(self) -> list[Recipe]:
        return sorted(self.recipes, key=lambda recipe: recipe.key())

    def _reached_keys(self, start: Recipe) -> set[str]:
        """The keys of all recipes, also unknown ones, that `with` lines lead to."""
        reached: set[str] = set()
        waiting = [start]
        while waiting:
            for name in waiting.pop().parts():
                key = name.lower()
                if key in reached:
                    continue
                reached.add(key)
                other = self.find(name)
                if other is not None:
                    waiting.append(other)
        return reached

    def contains_itself(self, recipe: Recipe) -> bool:
        key = recipe.key()
        if key not in self._circular:
            self._circular[key] = key in self._reached_keys(recipe)
        return self._circular[key]

    def is_bad(self, recipe: Recipe) -> bool:
        """Whether its ingredients cannot be worked out."""
        if self.contains_itself(recipe):
            return True
        for key in self._reached_keys(recipe):
            other = self.find(key)
            if other is None or self.contains_itself(other):
                return True
        return False

    def _total_for_one(self, recipe: Recipe) -> Stock:
        """All that one serving of a recipe that is not bad needs."""
        key = recipe.key()
        if key in self._totals:
            return self._totals[key]
        total: Stock = {}
        for ingredient in recipe.ingredients:
            if ingredient.amount is not None:
                entry = (ingredient.name, ingredient.amount.kind)
                add_to_stock(total, entry, ingredient.amount.quantity / recipe.servings)
                continue
            other = self.find(ingredient.name)
            if other is not None:
                share = ingredient.servings / recipe.servings
                for entry, quantity in self._total_for_one(other).items():
                    add_to_stock(total, entry, quantity * share)
        self._totals[key] = total
        return total

    def total(self, portions: list[Portion]) -> Stock:
        """All that the portions need together; none of them may be bad."""
        result: Stock = {}
        for portion in portions:
            for entry, quantity in self._total_for_one(portion.recipe).items():
                add_to_stock(result, entry, quantity * portion.servings)
        return result
