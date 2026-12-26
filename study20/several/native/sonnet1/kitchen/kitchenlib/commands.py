"""The commands. Each returns (lines to print, exit status)."""
import os

from kitchenlib import amounts
from kitchenlib import render
from kitchenlib.aisles import load_aisles
from kitchenlib.book import load_book
from kitchenlib.errors import impossible
from kitchenlib.graph import Totals
from kitchenlib.graph import contains_itself
from kitchenlib.graph import is_bad
from kitchenlib.pantry import add_to
from kitchenlib.pantry import load_pantry
from kitchenlib.pantry import missing_from
from kitchenlib.pantry import save_pantry


def find_recipe(book, wanted):
    """The recipe and the servings for one RECIPE argument."""
    key = wanted.name.lower()
    if key not in book.by_key:
        raise impossible("unknown recipe " + wanted.name)
    recipe = book.by_key[key]
    servings = wanted.servings
    if servings is None:
        servings = recipe.serves
    return (recipe, servings)


def choose(book, wanted_list):
    """Look up RECIPE arguments that must be cookable."""
    chosen = []
    for wanted in wanted_list:
        recipe, servings = find_recipe(book, wanted)
        if is_bad(book, recipe):
            raise impossible("bad recipe " + recipe.name)
        chosen.append((recipe, servings))
    return chosen


def total_of(book, chosen):
    totals = Totals(book)
    needed = {}
    for recipe, servings in chosen:
        totals.add_servings(needed, recipe, servings)
    return needed


def list_recipes(request):
    book = load_book(request.book)
    lines = []
    for recipe in book.sorted_recipes():
        if request.tag is not None and request.tag not in recipe.tags:
            continue
        line = recipe.name + " (" + str(recipe.serves) + ")"
        if len(recipe.tags) > 0:
            line += ": " + ", ".join(recipe.tags)
        lines.append(line)
    return (lines, 0)


def show(request):
    book = load_book(request.book)
    recipe, servings = find_recipe(book, request.recipes[0])
    return (render.show(recipe, servings, request.style), 0)


def write_list(path, lines):
    try:
        folder = os.path.dirname(path)
        if folder != "":
            os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("".join([line + "\n" for line in lines]))
    except OSError:
        raise impossible("cannot write " + path)


def shop(request):
    book = load_book(request.book)
    stock = {}
    if not request.take_all:
        stock = load_pantry(request.pantry)
    aisles = None
    if request.aisles is not None:
        aisles = load_aisles(request.aisles)
    chosen = choose(book, request.recipes)
    needed = missing_from(stock, total_of(book, chosen))
    groups = render.group_entries(sorted(needed.keys()), aisles)
    if request.style == "json":
        lines = render.shop_json(chosen, groups, needed)
    elif request.style == "markdown":
        lines = render.shop_markdown(chosen, groups, needed)
    else:
        lines = render.shop_text(chosen, groups, needed)
    if request.out is None:
        return (lines, 0)
    write_list(request.out, lines)
    return (["wrote " + request.out + " (" + str(len(needed)) + " items)"], 0)


def cook(request):
    book = load_book(request.book)
    stock = load_pantry(request.pantry)
    chosen = choose(book, request.recipes)
    needed = total_of(book, chosen)
    missing = missing_from(stock, needed)
    if len(missing) > 0:
        lines = ["missing " + amounts.format_entry(key, missing[key]) for key in sorted(missing.keys())]
        return (lines, 4)
    for key in needed:
        stock[key] = stock[key] - needed[key]
    save_pantry(request.pantry, stock)
    return (["cooked " + recipe.name + " (" + str(servings) + ")" for recipe, servings in chosen], 0)


def ready(request):
    book = load_book(request.book)
    stock = load_pantry(request.pantry)
    totals = Totals(book)
    lines = []
    for recipe in book.sorted_recipes():
        if is_bad(book, recipe):
            lines.append("bad " + recipe.name)
            continue
        needed = {}
        totals.add_servings(needed, recipe, recipe.serves)
        count = len(missing_from(stock, needed))
        if count == 0:
            lines.append("yes " + recipe.name)
        else:
            lines.append("no " + recipe.name + " (" + str(count) + " missing)")
    return (lines, 0)


def add(request):
    stock = load_pantry(request.pantry)
    key = (request.item.lower(), request.amount.kind)
    add_to(stock, key, request.amount.value)
    save_pantry(request.pantry, stock)
    return ([key[0] + ": " + amounts.format_amount(stock[key], key[1])], 0)


def show_pantry(request):
    stock = load_pantry(request.pantry)
    return (render.pantry_lines(stock, request.style), 0)


def mixed_kinds(book):
    """Faults for items that are measured in more than one way."""
    kinds = {}
    for recipe in book.recipes:
        for use in recipe.uses:
            item = use.item.lower()
            if item not in kinds:
                kinds[item] = set()
            kinds[item].add(use.amount.kind)
    faults = []
    for item in sorted(kinds.keys()):
        if len(kinds[item]) > 1:
            names = [amounts.KIND_NAMES[kind] for kind in sorted(kinds[item])]
            faults.append(item + ": measured by " + " and ".join(names))
    return faults


def check(request):
    book = load_book(request.book)
    faults = []
    for recipe in book.recipes:
        for part in recipe.withs:
            if part.key not in book.by_key:
                faults.append(recipe.name + ": unknown recipe " + part.name)
        if contains_itself(book, recipe):
            faults.append(recipe.name + ": contains itself")
    faults.extend(mixed_kinds(book))
    if len(faults) > 0:
        return (faults, 1)
    return (["ok, " + str(len(book.recipes)) + " recipes"], 0)
