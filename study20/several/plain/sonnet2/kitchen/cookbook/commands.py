"""The commands. Each returns the text for stdout or raises a Failure."""
from .amounts import KIND_NAMES, format_amount, format_entry
from .errors import Failure, NotPossible
from .files.aisles import load_aisles
from .files.book import load_book
from .files.pantry import load_pantry, save_pantry, write_text
from .graph import Kitchen, contains_itself
from .output import lines, pantry, shop, show


def _in_list_order(recipes):
    return [recipes[key] for key in sorted(recipes)]


def _find(recipes, name):
    recipe = recipes.get(name.lower())
    if recipe is None:
        raise NotPossible(f"unknown recipe {name}")
    return recipe


def _wanted(kitchen, requests):
    """(recipe, servings) of each (name, servings or None) that is wanted."""
    wanted = []
    for name, servings in requests:
        recipe = _find(kitchen.recipes, name)
        if kitchen.is_bad(recipe):
            raise NotPossible(f"bad recipe {recipe.name}")
        wanted.append((recipe, servings or recipe.serves))
    return wanted


def _total(kitchen, wanted):
    total = {}
    for recipe, servings in wanted:
        for entry, quantity in kitchen.needs(recipe, servings).items():
            total[entry] = total.get(entry, 0) + quantity
    return total


def _missing(needed, stock):
    return {entry: quantity - stock.get(entry, 0)
            for entry, quantity in needed.items()
            if quantity > stock.get(entry, 0)}


def list_recipes(book, tag=None):
    out = []
    for recipe in _in_list_order(load_book(book)):
        if tag is None or tag in recipe.tags:
            tags = f": {', '.join(recipe.tags)}" if recipe.tags else ""
            out.append(f"{recipe.name} ({recipe.serves}){tags}")
    return lines(out)


def show_recipe(book, request, output_format):
    recipes = load_book(book)
    name, servings = request
    recipe = _find(recipes, name)
    return show.FORMATS[output_format](recipe, servings or recipe.serves)


def shopping(book, pantry_path, requests, output_format, aisles_path, out, everything):
    recipes = load_book(book)
    stock = {} if everything else load_pantry(pantry_path)
    aisles = None if aisles_path is None else load_aisles(aisles_path)
    kitchen = Kitchen(recipes)
    wanted = _wanted(kitchen, requests)
    entries = _missing(_total(kitchen, wanted), stock)
    text = shop.FORMATS[output_format](wanted, entries, aisles)
    if out is None:
        return text
    write_text(out, text)
    return f"wrote {out} ({len(entries)} items)\n"


def cook(book, pantry_path, requests):
    recipes = load_book(book)
    stock = load_pantry(pantry_path)
    kitchen = Kitchen(recipes)
    wanted = _wanted(kitchen, requests)
    needed = _total(kitchen, wanted)
    missing = _missing(needed, stock)
    if missing:
        raise NotPossible(*(f"missing {format_entry(*pair)}"
                            for pair in sorted(missing.items())))
    for entry, quantity in needed.items():
        stock[entry] -= quantity
    save_pantry(pantry_path, stock)
    return lines(f"cooked {recipe.name} ({servings})" for recipe, servings in wanted)


def ready(book, pantry_path):
    recipes = load_book(book)
    stock = load_pantry(pantry_path)
    kitchen = Kitchen(recipes)
    out = []
    for recipe in _in_list_order(recipes):
        if kitchen.is_bad(recipe):
            out.append(f"bad {recipe.name}")
            continue
        missing = _missing(kitchen.needs(recipe, recipe.serves), stock)
        out.append(f"no {recipe.name} ({len(missing)} missing)" if missing
                   else f"yes {recipe.name}")
    return lines(out)


def add(pantry_path, ingredient):
    stock = load_pantry(pantry_path)
    stock[ingredient.entry] += ingredient.amount.quantity
    save_pantry(pantry_path, stock)
    amount = format_amount(ingredient.amount.kind, stock[ingredient.entry])
    return f"{ingredient.item}: {amount}\n"


def show_pantry(pantry_path, output_format):
    return pantry.FORMATS[output_format](load_pantry(pantry_path))


def check(book):
    recipes = load_book(book)
    faults = []
    for key, recipe in recipes.items():
        faults += [f"{recipe.name}: unknown recipe {portion.name}"
                   for portion in recipe.portions if portion.key not in recipes]
        if contains_itself(recipes, key):
            faults.append(f"{recipe.name}: contains itself")
    kinds = {}
    for recipe in recipes.values():
        for ingredient in recipe.uses:
            kinds.setdefault(ingredient.item, set()).add(ingredient.amount.kind)
    for item, found in sorted(kinds.items()):
        if len(found) > 1:
            names = " and ".join(KIND_NAMES[kind] for kind in sorted(found))
            faults.append(f"{item}: measured by {names}")
    if faults:
        raise Failure(*faults)
    return f"ok, {len(recipes)} recipes\n"
