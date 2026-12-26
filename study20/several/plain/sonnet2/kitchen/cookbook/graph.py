"""Following the `with` lines of recipes. No recursion: chains may be long."""
from .amounts import new_totals


def _known_parts(recipes, key):
    return [p.key for p in recipes[key].portions if p.key in recipes]


def contains_itself(recipes, start):
    seen = set()
    pending = _known_parts(recipes, start)
    while pending:
        key = pending.pop()
        if key == start:
            return True
        if key not in seen:
            seen.add(key)
            pending += _known_parts(recipes, key)
    return False


class Kitchen:
    """Works out which recipes are bad and what one serving of the others needs."""

    def __init__(self, recipes):
        self.recipes = recipes
        self._per_serving = {}  # key -> totals, or None for a bad recipe

    def is_bad(self, recipe):
        return self._solve(recipe.key) is None

    def needs(self, recipe, servings):
        """Totals of all ingredients; the recipe must not be bad."""
        totals = new_totals()
        for entry, quantity in self._solve(recipe.key).items():
            totals[entry] = quantity * servings
        return totals

    def _solve(self, start):
        solved = self._per_serving
        path = [start]
        on_path = set()
        while path:
            key = path[-1]
            if key in solved:
                path.pop()
                continue
            portions = self.recipes[key].portions
            if key not in on_path:
                on_path.add(key)
                if any(p.key not in self.recipes or p.key in on_path for p in portions):
                    # Everything on the path leads here, so all of it is bad.
                    solved.update(dict.fromkeys(on_path))
                    break
                path += [p.key for p in portions if p.key not in solved]
                continue
            solved[key] = self._combine(self.recipes[key])
            on_path.discard(key)
            path.pop()
        return solved[start]

    def _combine(self, recipe):
        totals = new_totals()
        for ingredient in recipe.uses:
            totals[ingredient.entry] += ingredient.amount.quantity
        for portion in recipe.portions:
            part = self._per_serving[portion.key]
            if part is None:
                return None
            for entry, quantity in part.items():
                totals[entry] += quantity * portion.servings
        return {entry: quantity / recipe.serves for entry, quantity in totals.items()}
