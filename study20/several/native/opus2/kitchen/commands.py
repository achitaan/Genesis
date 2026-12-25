"""The commands. Each returns the exit status."""

from amounts import (
    KIND_NAMES,
    Amount,
    add_to_stock,
    missing_from,
    show_amount,
    show_entry,
)
from errors import UnusableRecipe
from files.aisles import Aisles, load_aisles
from files.book import load_book
from files.lines import write_lines
from files.pantry import load_pantry, save_pantry
from formats.pantry import format_pantry
from formats.recipe import format_recipe
from formats.shopping import format_shopping_list
from recipes import Book, Portion

DONE = 0
FOUND_FAULTS = 1
NOT_POSSIBLE = 4


class Wanted:
    """A RECIPE of the command line; `servings` is 0 if it has no `:N`."""

    def __init__(self, name: str, servings: int) -> None:
        self.name = name
        self.servings = servings


def _print_lines(lines: list[str]) -> None:
    for line in lines:
        print(line)


def _find_portion(book: Book, wanted: Wanted) -> Portion:
    recipe = book.find(wanted.name)
    if recipe is None:
        raise UnusableRecipe(f"unknown recipe {wanted.name}")
    return Portion(recipe, wanted.servings or recipe.servings)


def _find_usable_portions(book: Book, all_wanted: list[Wanted]) -> list[Portion]:
    portions: list[Portion] = []
    for wanted in all_wanted:
        portion = _find_portion(book, wanted)
        if book.is_bad(portion.recipe):
            raise UnusableRecipe(f"bad recipe {portion.recipe.name}")
        portions.append(portion)
    return portions


def list_recipes(book_path: str, tag: str) -> int:
    """Lists the recipes with this tag, or all if it is empty."""
    for recipe in load_book(book_path).sorted_recipes():
        if tag and tag not in recipe.tags:
            continue
        line = f"{recipe.name} ({recipe.servings})"
        if recipe.tags:
            line += f": {', '.join(recipe.tags)}"
        print(line)
    return DONE


def show(wanted: Wanted, book_path: str, form: str) -> int:
    portion = _find_portion(load_book(book_path), wanted)
    _print_lines(format_recipe(portion, form))
    return DONE


def shop(
    all_wanted: list[Wanted],
    book_path: str,
    pantry_path: str,
    aisles_path: str,
    form: str,
    out: str,
) -> int:
    """Without a pantry_path everything is bought; the last texts may be empty."""
    book = load_book(book_path)
    stock = load_pantry(pantry_path) if pantry_path else {}
    aisles: Aisles | None = None
    if aisles_path:
        aisles = load_aisles(aisles_path)
    portions = _find_usable_portions(book, all_wanted)
    needed = missing_from(stock, book.total(portions))
    lines = format_shopping_list(portions, needed, aisles, form)
    if out:
        write_lines(out, lines)
        print(f"wrote {out} ({len(needed)} items)")
    else:
        _print_lines(lines)
    return DONE


def cook(all_wanted: list[Wanted], book_path: str, pantry_path: str) -> int:
    book = load_book(book_path)
    stock = load_pantry(pantry_path)
    portions = _find_usable_portions(book, all_wanted)
    needed = book.total(portions)
    missing = missing_from(stock, needed)
    if missing:
        for entry in sorted(missing):
            print(f"missing {show_entry(entry, missing[entry])}")
        return NOT_POSSIBLE
    for entry, quantity in needed.items():
        add_to_stock(stock, entry, -quantity)
    save_pantry(pantry_path, stock)
    for portion in portions:
        print(f"cooked {portion.recipe.name} ({portion.servings})")
    return DONE


def ready(book_path: str, pantry_path: str) -> int:
    book = load_book(book_path)
    stock = load_pantry(pantry_path)
    for recipe in book.sorted_recipes():
        if book.is_bad(recipe):
            print(f"bad {recipe.name}")
            continue
        missing = missing_from(stock, book.total([Portion(recipe, recipe.servings)]))
        if missing:
            print(f"no {recipe.name} ({len(missing)} missing)")
        else:
            print(f"yes {recipe.name}")
    return DONE


def add(amount: Amount, item: str, pantry_path: str) -> int:
    stock = load_pantry(pantry_path)
    entry = (item, amount.kind)
    add_to_stock(stock, entry, amount.quantity)
    save_pantry(pantry_path, stock)
    print(f"{item}: {show_amount(stock[entry], amount.kind)}")
    return DONE


def pantry(pantry_path: str, form: str) -> int:
    _print_lines(format_pantry(load_pantry(pantry_path), form))
    return DONE


def _recipe_faults(book: Book) -> list[str]:
    faults: list[str] = []
    for recipe in book.recipes:
        for name in recipe.parts():
            if book.find(name) is None:
                faults.append(f"{recipe.name}: unknown recipe {name}")
        if book.contains_itself(recipe):
            faults.append(f"{recipe.name}: contains itself")
    return faults


def _item_faults(book: Book) -> list[str]:
    kinds: dict[str, set[int]] = {}
    for recipe in book.recipes:
        for ingredient in recipe.ingredients:
            if ingredient.amount is not None:
                if ingredient.name not in kinds:
                    kinds[ingredient.name] = set()
                kinds[ingredient.name].add(ingredient.amount.kind)
    faults: list[str] = []
    for item in sorted(kinds):
        if len(kinds[item]) > 1:
            names = [KIND_NAMES[kind] for kind in sorted(kinds[item])]
            faults.append(f"{item}: measured by {' and '.join(names)}")
    return faults


def check(book_path: str) -> int:
    book = load_book(book_path)
    faults = _recipe_faults(book) + _item_faults(book)
    if faults:
        _print_lines(faults)
        return FOUND_FAULTS
    print(f"ok, {len(book.recipes)} recipes")
    return DONE
