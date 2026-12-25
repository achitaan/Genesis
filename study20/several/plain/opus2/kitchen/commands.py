"""Carrying out the requests of the command line; each returns the exit status."""

import os

import commandline
from files.aislesfile import read_aisles
from files.bookfile import read_book
from files.pantryfile import read_pantry, write_pantry
from files.textio import write_lines
from recipes.faults import FaultFinder
from recipes.model import Order
from recipes.needs import NeedsCalculator
from reports.pantry import PANTRY_FORMATS
from reports.recipe import RECIPE_FORMATS
from reports.shopping import SHOPPING_FORMATS

DONE, FOUND_FAULTS, NOT_POSSIBLE = 0, 1, 4


class UnusableRecipe(Exception):
    """A recipe on the command line cannot be used; the text says why."""


def run_command(request):
    try:
        return _COMMANDS[type(request)](request)
    except UnusableRecipe as error:
        print(error)
        return NOT_POSSIBLE


def _list(request):
    for recipe in read_book(request.book).recipes_by_name():
        if request.tag is None or request.tag in recipe.tags:
            tags = f": {', '.join(recipe.tags)}" if recipe.tags else ""
            print(f"{recipe.name} ({recipe.serves}){tags}")
    return DONE


def _show(request):
    order = _find_order(read_book(request.book), request.wanted)
    _print_lines(RECIPE_FORMATS[request.format](order))
    return DONE


def _shop(request):
    book = read_book(request.book)
    pantry = None if request.pantry is None else read_pantry(request.pantry)
    aisles = None if request.aisles is None else read_aisles(request.aisles)
    orders = _usable_orders(book, request.wanted)
    to_buy = NeedsCalculator(book).total(orders)
    if pantry is not None:
        to_buy = to_buy.without(pantry)
    lines = SHOPPING_FORMATS[request.format](orders, to_buy.items(), aisles)
    if request.out is None:
        _print_lines(lines)
    else:
        os.makedirs(os.path.dirname(request.out) or ".", exist_ok=True)
        write_lines(request.out, lines)
        print(f"wrote {request.out} ({len(to_buy)} items)")
    return DONE


def _cook(request):
    book = read_book(request.book)
    pantry = read_pantry(request.pantry)
    orders = _usable_orders(book, request.wanted)
    needed = NeedsCalculator(book).total(orders)
    missing = needed.without(pantry)
    if missing:
        _print_lines(f"missing {amount} {item}" for item, amount in missing.items())
        return NOT_POSSIBLE
    write_pantry(request.pantry, pantry.without(needed))
    _print_lines(f"cooked {order.recipe.name} ({order.servings})" for order in orders)
    return DONE


def _ready(request):
    book = read_book(request.book)
    pantry = read_pantry(request.pantry)
    faults, needs = FaultFinder(book), NeedsCalculator(book)
    for recipe in book.recipes_by_name():
        if faults.is_bad(recipe):
            print(f"bad {recipe.name}")
        elif missing := needs.total([Order(recipe, recipe.serves)]).without(pantry):
            print(f"no {recipe.name} ({len(missing)} missing)")
        else:
            print(f"yes {recipe.name}")
    return DONE


def _add(request):
    pantry = read_pantry(request.pantry)
    pantry.add(request.item, request.amount)
    write_pantry(request.pantry, pantry)
    print(f"{request.item}: {pantry.amount(request.item, request.amount.kind)}")
    return DONE


def _pantry(request):
    _print_lines(PANTRY_FORMATS[request.format](read_pantry(request.pantry).items()))
    return DONE


def _check(request):
    book = read_book(request.book)
    finder = FaultFinder(book)
    faults = []
    for recipe in book.recipes():
        faults += [f"{recipe.name}: unknown recipe {name}" for name in finder.unknown_parts(recipe)]
        if finder.contains_itself(recipe):
            faults.append(f"{recipe.name}: contains itself")
    for item, kinds in finder.items_of_several_kinds():
        faults.append(f"{item}: measured by {' and '.join(kind.name.lower() for kind in kinds)}")
    if faults:
        _print_lines(faults)
        return FOUND_FAULTS
    print(f"ok, {len(book.recipes())} recipes")
    return DONE


_COMMANDS = {
    commandline.ListRequest: _list,
    commandline.ShowRequest: _show,
    commandline.ShopRequest: _shop,
    commandline.CookRequest: _cook,
    commandline.ReadyRequest: _ready,
    commandline.AddRequest: _add,
    commandline.PantryRequest: _pantry,
    commandline.CheckRequest: _check,
}


def _find_order(book, wanted):
    recipe = book.find(wanted.name)
    if recipe is None:
        raise UnusableRecipe(f"unknown recipe {wanted.name}")
    return Order(recipe, recipe.serves if wanted.servings is None else wanted.servings)


def _usable_orders(book, wanted_recipes):
    """The orders for recipes whose needs can be worked out."""
    faults = FaultFinder(book)
    orders = []
    for wanted in wanted_recipes:
        order = _find_order(book, wanted)
        if faults.is_bad(order.recipe):
            raise UnusableRecipe(f"bad recipe {order.recipe.name}")
        orders.append(order)
    return orders


def _print_lines(lines):
    for line in lines:
        print(line)
