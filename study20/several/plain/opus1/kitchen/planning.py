"""Follows the `with` lines of recipes and adds up what they need."""

from collections import Counter, defaultdict
from fractions import Fraction

from amounts import Stock


class Planner:
    def __init__(self, book):
        self._book = book
        self._reached = {}

    def _reached_from(self, recipe):
        """The keys of all recipes that the `with` lines of recipe lead to.

        The recipe itself is only among them if it contains itself; keys of
        recipes that are not in the book are included.
        """
        if recipe.key not in self._reached:
            reached = set()
            waiting = [recipe]
            while waiting:
                for part in waiting.pop().parts():
                    if part.key not in reached:
                        reached.add(part.key)
                        if part.key in self._book:
                            waiting.append(self._book[part.key])
            self._reached[recipe.key] = reached
        return self._reached[recipe.key]

    def contains_itself(self, recipe):
        return recipe.key in self._reached_from(recipe)

    def is_bad(self, recipe):
        """Whether the recipe leads to an unknown or a circular one."""
        return self.contains_itself(recipe) or any(
            key not in self._book or self.contains_itself(self._book[key])
            for key in self._reached_from(recipe)
        )

    def needs(self, orders):
        """Adds up the ingredients of orders, pairs of recipe and servings.

        None of the recipes may be bad.
        """
        total = Stock()
        for recipe, servings in self._all_servings(orders):
            for use in recipe.uses():
                total.add(use.entry, use.value * servings / recipe.serves)
        return total

    def _all_servings(self, orders):
        """Yields each recipe involved once, with all its servings.

        A recipe comes after every recipe that contains it, so that its
        servings are complete by then.
        """
        servings = defaultdict(Fraction)
        involved = {}
        for recipe, wanted in orders:
            servings[recipe.key] += wanted
            for key in {recipe.key} | self._reached_from(recipe):
                involved[key] = self._book[key]
        containers = Counter(
            part.key for recipe in involved.values() for part in recipe.parts()
        )
        ready = [recipe for key, recipe in involved.items() if not containers[key]]
        while ready:
            recipe = ready.pop()
            yield recipe, servings[recipe.key]
            for part in recipe.parts():
                servings[part.key] += part.servings * servings[recipe.key] / recipe.serves
                containers[part.key] -= 1
                if not containers[part.key]:
                    ready.append(self._book[part.key])
