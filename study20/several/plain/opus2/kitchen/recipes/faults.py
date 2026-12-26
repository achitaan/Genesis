"""Faults of a book."""


class FaultFinder:
    def __init__(self, book):
        self._book = book
        self._reached = {}  # recipe name -> names of the recipes that its parts lead to

    def unknown_parts(self, recipe):
        """The names of parts that are not in the book, as written."""
        return [part.recipe_name for part in recipe.parts if self._book.find(part.recipe_name) is None]

    def contains_itself(self, recipe):
        return recipe.name in self._names_reached(recipe)

    def is_bad(self, recipe):
        """Whether the needs of the recipe cannot be worked out."""
        involved = [recipe] + [self._book.find(name) for name in self._names_reached(recipe)]
        return any(self.unknown_parts(other) or self.contains_itself(other) for other in involved)

    def items_of_several_kinds(self):
        """Pairs of an item and its kinds, sorted, for items with more than one kind."""
        kinds = {}
        for recipe in self._book.recipes():
            for use in recipe.uses:
                kinds.setdefault(use.item, set()).add(use.amount.kind)
        return [(item, sorted(found)) for item, found in sorted(kinds.items()) if len(found) > 1]

    def _names_reached(self, recipe):
        if recipe.name not in self._reached:
            reached, waiting = set(), [recipe]
            while waiting:
                for part in waiting.pop().parts:
                    other = self._book.find(part.recipe_name)
                    if other is not None and other.name not in reached:
                        reached.add(other.name)
                        waiting.append(other)
            self._reached[recipe.name] = reached
        return self._reached[recipe.name]
