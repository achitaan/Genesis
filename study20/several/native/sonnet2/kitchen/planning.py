"""Which recipes can be used, and what they need."""
from fractions import Fraction

from data.book import Book, Recipe
from data.entries import add_to, entry_key


def parts_known(recipe: Recipe, per_serving: dict[str, dict[str, Fraction]]) -> bool:
    for ingredient in recipe.ingredients:
        if ingredient.is_recipe and ingredient.name.lower() not in per_serving:
            return False
    return True


def one_serving(recipe: Recipe,
                per_serving: dict[str, dict[str, Fraction]]) -> dict[str, Fraction]:
    totals: dict[str, Fraction] = {}
    for ingredient in recipe.ingredients:
        if ingredient.is_recipe:
            for key, value in per_serving[ingredient.name.lower()].items():
                add_to(totals, key, value * ingredient.value / recipe.serves)
        else:
            key = entry_key(ingredient.name, ingredient.kind)
            add_to(totals, key, ingredient.value / recipe.serves)
    return totals


def serving_needs(book: Book) -> dict[str, dict[str, Fraction]]:
    """What one serving of each good recipe needs; bad ones are left out."""
    per_serving: dict[str, dict[str, Fraction]] = {}
    waiting = list(book.recipes)
    progress = True
    while progress:
        progress = False
        later: list[Recipe] = []
        for recipe in reversed(waiting):
            if parts_known(recipe, per_serving):
                per_serving[recipe.name.lower()] = one_serving(recipe, per_serving)
                progress = True
            else:
                later.append(recipe)
        later.reverse()
        waiting = later
    return per_serving


def contains_itself(book: Book, start: Recipe) -> bool:
    seen: set[str] = set()
    waiting: list[Recipe] = [start]
    while len(waiting) > 0:
        recipe = waiting.pop()
        for ingredient in recipe.ingredients:
            if not ingredient.is_recipe or not book.has(ingredient.name):
                continue
            part = book.find(ingredient.name)
            if part.name == start.name:
                return True
            if part.name not in seen:
                seen.add(part.name)
                waiting.append(part)
    return False
