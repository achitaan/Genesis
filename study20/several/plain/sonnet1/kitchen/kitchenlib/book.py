"""The book: recipes and how they contain one another."""
from . import stock
from .model import Use, With
from .text import key


class Book:
    def __init__(self, recipes):
        self.recipes = recipes  # in file order
        self._by_key = {key(r.name): r for r in recipes}
        self._bad = None
        self._per_serving = {}

    def find(self, name):
        return self._by_key.get(key(name))

    def sorted_recipes(self):
        return sorted(self.recipes, key=lambda r: key(r.name))

    def _children(self, recipe):
        """The keys named by the with lines of a recipe."""
        return [key(part.name) for part in recipe.ingredients
                if isinstance(part, With)]

    def contains_itself(self, recipe):
        start = key(recipe.name)
        seen = set()
        pending = self._children(recipe)
        while pending:
            current = pending.pop()
            if current == start:
                return True
            if current in seen or current not in self._by_key:
                continue
            seen.add(current)
            pending.extend(self._children(self._by_key[current]))
        return False

    def is_bad(self, recipe):
        if self._bad is None:
            self._bad = self._find_bad()
        return key(recipe.name) in self._bad

    def _find_bad(self):
        """All recipes that lead to a missing or self-containing recipe."""
        parents = {}
        bad = []
        for name, recipe in self._by_key.items():
            for child in self._children(recipe):
                parents.setdefault(child, []).append(name)
                if child not in self._by_key:
                    bad.append(name)
            if self.contains_itself(recipe):
                bad.append(name)
        result = set()
        while bad:
            name = bad.pop()
            if name not in result:
                result.add(name)
                bad.extend(parents.get(name, []))
        return result

    def needs(self, recipe, servings):
        """Everything needed for a recipe that is not bad."""
        total = stock.new_stock()
        stock.add(total, self._one_serving(recipe), servings)
        return total

    def _one_serving(self, recipe):
        """Totals of one serving, worked out bottom up without recursion."""
        pending = [recipe]
        while pending:
            current = pending[-1]
            waiting = [self._by_key[c] for c in self._children(current)
                       if c not in self._per_serving]
            if waiting:
                pending.extend(waiting)
                continue
            pending.pop()
            total = stock.new_stock()
            for part in current.ingredients:
                if isinstance(part, Use):
                    total[part.item, part.kind] += part.value
                else:
                    stock.add(total, self._per_serving[key(part.name)],
                              part.servings)
            self._per_serving[key(current.name)] = {
                entry: value / current.serves
                for entry, value in total.items()}
        return self._per_serving[key(recipe.name)]
