"""The commands. Each takes a Request and returns its Result."""

from dataclasses import dataclass

from amounts import Entry, format_amount, format_entry
from errors import NotPossible
from files.aisles import read_aisles
from files.book import read_book
from files.lines import write_lines
from files.pantry import read_pantry, write_pantry
from planning import Planner
from reports.layout import title_with_servings
from reports.pantry import pantry_lines
from reports.recipe import fault_lines, list_line, recipe_lines
from reports.shopping import shopping_lines


@dataclass
class Request:
    """A command line whose values have been checked."""

    book: str = "recipes.txt"
    pantry: str = "pantry.txt"
    format: str = "text"
    tag: str | None = None
    aisles: str | None = None
    out: str | None = None
    all: bool = False
    recipes: tuple = ()  # pairs of a name and the servings or None
    amount: object = None
    item: str = ""


@dataclass
class Result:
    lines: list
    status: int = 0


def _find_orders(request, book, planner=None):
    """Looks up the recipes asked for; bad ones are refused with a planner."""
    orders = []
    for name, servings in request.recipes:
        recipe = book.get(name.lower())
        if recipe is None:
            raise NotPossible(f"unknown recipe {name}")
        if planner and planner.is_bad(recipe):
            raise NotPossible(f"bad recipe {recipe.name}")
        orders.append((recipe, servings or recipe.serves))
    return orders


def _sorted_recipes(book):
    return [book[key] for key in sorted(book)]


def list_recipes(request):
    recipes = _sorted_recipes(read_book(request.book))
    return Result([
        list_line(recipe)
        for recipe in recipes
        if request.tag is None or request.tag in recipe.tags
    ])


def show(request):
    [(recipe, servings)] = _find_orders(request, read_book(request.book))
    return Result(recipe_lines(recipe, servings, request.format))


def shop(request):
    book = read_book(request.book)
    pantry = None if request.all else read_pantry(request.pantry)
    aisles = None if request.aisles is None else read_aisles(request.aisles)
    planner = Planner(book)
    orders = _find_orders(request, book, planner)
    stock = planner.needs(orders)
    if pantry is not None:
        stock = stock.without(pantry)
    lines = shopping_lines(orders, stock, aisles, request.format)
    if request.out is None:
        return Result(lines)
    write_lines(request.out, lines)
    return Result([f"wrote {request.out} ({len(stock)} items)"])


def cook(request):
    book = read_book(request.book)
    pantry = read_pantry(request.pantry)
    planner = Planner(book)
    orders = _find_orders(request, book, planner)
    needs = planner.needs(orders)
    missing = needs.without(pantry).entries()
    if missing:
        lines = [f"missing {format_entry(entry, value)}" for entry, value in missing]
        return Result(lines, NotPossible.status)
    write_pantry(request.pantry, pantry.without(needs))
    return Result([f"cooked {title_with_servings(*order)}" for order in orders])


def ready(request):
    book = read_book(request.book)
    pantry = read_pantry(request.pantry)
    planner = Planner(book)
    lines = []
    for recipe in _sorted_recipes(book):
        if planner.is_bad(recipe):
            lines.append(f"bad {recipe.name}")
            continue
        missing = planner.needs([(recipe, recipe.serves)]).without(pantry)
        if missing:
            lines.append(f"no {recipe.name} ({len(missing)} missing)")
        else:
            lines.append(f"yes {recipe.name}")
    return Result(lines)


def add(request):
    pantry = read_pantry(request.pantry)
    entry = Entry(request.item, request.amount.kind)
    pantry.add(entry, request.amount.value)
    write_pantry(request.pantry, pantry)
    return Result([f"{entry.item}: {format_amount(pantry.value(entry), entry.kind)}"])


def show_pantry(request):
    return Result(pantry_lines(read_pantry(request.pantry), request.format))


def check(request):
    book = read_book(request.book)
    faults = fault_lines(book, Planner(book))
    if faults:
        return Result(faults, 1)
    return Result([f"ok, {len(book)} recipes"])
