"""How recipes use one another."""
from kitchenlib.pantry import add_to


def reachable(book, recipe):
    """Keys named by `with` lines, followed downwards from `recipe`."""
    found = set()
    todo = [recipe]
    while len(todo) > 0:
        current = todo.pop()
        for part in current.withs:
            if part.key not in found:
                found.add(part.key)
                if part.key in book.by_key:
                    todo.append(book.by_key[part.key])
    return found


def contains_itself(book, recipe):
    return recipe.key in reachable(book, recipe)


def is_bad(book, recipe):
    for key in reachable(book, recipe) | {recipe.key}:
        if key not in book.by_key:
            return True
        if contains_itself(book, book.by_key[key]):
            return True
    return False


class Totals:
    """Ingredients per serving of good recipes, worked out once each."""

    def __init__(self, book):
        self.book = book
        self.known = {}

    def per_serving(self, recipe):
        todo = [recipe]
        while len(todo) > 0:
            current = todo[-1]
            waiting = [self.book.by_key[part.key] for part in current.withs if part.key not in self.known]
            if len(waiting) > 0:
                todo.extend(waiting)
                continue
            todo.pop()
            if current.key not in self.known:
                self.known[current.key] = self.combine(current)
        return self.known[recipe.key]

    def combine(self, recipe):
        total = {}
        for use in recipe.uses:
            key = (use.item.lower(), use.amount.kind)
            add_to(total, key, use.amount.value / recipe.serves)
        for part in recipe.withs:
            inner = self.known[part.key]
            for key in inner:
                add_to(total, key, inner[key] * part.servings / recipe.serves)
        return total

    def add_servings(self, total, recipe, servings):
        unit = self.per_serving(recipe)
        for key in unit:
            add_to(total, key, unit[key] * servings)
