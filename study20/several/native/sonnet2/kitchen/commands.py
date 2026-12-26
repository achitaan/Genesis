"""What the commands do."""
import os
import sys
from fractions import Fraction

from cli import Request
from data.aisles import Aisle, load_aisles
from data.amounts import KIND_NAMES, format_amount
from data.book import Book, Recipe, load_book
from data.entries import add_to, entry_key, item_of, kind_of
from data.files import FileProblem
from data.pantry import load_pantry, save_pantry
from planning import contains_itself, serving_needs
from render.pantry import pantry_json, pantry_markdown, pantry_text
from render.recipe import show_json, show_markdown, show_text
from render.shopping import Chosen, group_entries, shop_json, shop_markdown, shop_text


class NotPossible(Exception):
    """A RECIPE cannot be used; the message is the line to print."""


def emit(text: str) -> None:
    sys.stdout.write(text)


def list_recipes(request: Request) -> int:
    for recipe in load_book(request.book).sorted_recipes():
        if request.tag != "" and request.tag not in recipe.tags:
            continue
        line = recipe.name + " (" + str(recipe.serves) + ")"
        if len(recipe.tags) > 0:
            line += ": " + ", ".join(recipe.tags)
        emit(line + "\n")
    return 0


def show(request: Request) -> int:
    book = load_book(request.book)
    wanted = request.recipes[0]
    if not book.has(wanted.name):
        raise NotPossible("unknown recipe " + wanted.name)
    recipe = book.find(wanted.name)
    servings = wanted.servings if wanted.servings > 0 else recipe.serves
    if request.format == "json":
        emit(show_json(recipe, servings))
    elif request.format == "markdown":
        emit(show_markdown(recipe, servings))
    else:
        emit(show_text(recipe, servings))
    return 0


def choose(request: Request, book: Book,
           per_serving: dict[str, dict[str, Fraction]],
           total: dict[str, Fraction]) -> list[Chosen]:
    """Looks up the recipes asked for and adds their needs to `total`."""
    chosen: list[Chosen] = []
    for wanted in request.recipes:
        if not book.has(wanted.name):
            raise NotPossible("unknown recipe " + wanted.name)
        recipe = book.find(wanted.name)
        if recipe.name.lower() not in per_serving:
            raise NotPossible("bad recipe " + recipe.name)
        servings = wanted.servings if wanted.servings > 0 else recipe.serves
        for key, value in per_serving[recipe.name.lower()].items():
            add_to(total, key, value * servings)
        chosen.append(Chosen(recipe.name, servings))
    return chosen


def lacking(total: dict[str, Fraction], stock: dict[str, Fraction]) -> dict[str, Fraction]:
    missing: dict[str, Fraction] = {}
    for key, value in total.items():
        rest = value - stock.get(key, Fraction(0))
        if rest > 0:
            missing[key] = rest
    return missing


def write_out(path: str, text: str) -> None:
    folder = os.path.dirname(path)
    if folder != "":
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def shop(request: Request) -> int:
    book = load_book(request.book)
    stock: dict[str, Fraction] = {}
    if not request.everything:
        stock = load_pantry(request.pantry)
    aisles: list[Aisle] = []
    if request.has_aisles:
        aisles = load_aisles(request.aisles)
    total: dict[str, Fraction] = {}
    chosen = choose(request, book, serving_needs(book), total)
    needed = lacking(total, stock)
    groups = group_entries(sorted(needed.keys()), aisles, request.has_aisles)
    if request.format == "json":
        text = shop_json(chosen, groups, needed)
    elif request.format == "markdown":
        text = shop_markdown(chosen, groups, needed)
    else:
        text = shop_text(chosen, groups, needed)
    if not request.has_out:
        emit(text)
        return 0
    write_out(request.out, text)
    emit("wrote " + request.out + " (" + str(len(needed)) + " items)\n")
    return 0


def cook(request: Request) -> int:
    book = load_book(request.book)
    stock = load_pantry(request.pantry)
    total: dict[str, Fraction] = {}
    chosen = choose(request, book, serving_needs(book), total)
    missing = lacking(total, stock)
    if len(missing) > 0:
        for key in sorted(missing.keys()):
            amount = format_amount(missing[key], kind_of(key))
            emit("missing " + amount + " " + item_of(key) + "\n")
        return 4
    for key, value in total.items():
        stock[key] = stock[key] - value
    save_pantry(request.pantry, stock)
    for one in chosen:
        emit("cooked " + one.name + " (" + str(one.servings) + ")\n")
    return 0


def ready(request: Request) -> int:
    book = load_book(request.book)
    stock = load_pantry(request.pantry)
    per_serving = serving_needs(book)
    for recipe in book.sorted_recipes():
        if recipe.name.lower() not in per_serving:
            emit("bad " + recipe.name + "\n")
            continue
        total: dict[str, Fraction] = {}
        for key, value in per_serving[recipe.name.lower()].items():
            total[key] = value * recipe.serves
        count = len(lacking(total, stock))
        if count == 0:
            emit("yes " + recipe.name + "\n")
        else:
            emit("no " + recipe.name + " (" + str(count) + " missing)\n")
    return 0


def add(request: Request) -> int:
    stock = load_pantry(request.pantry)
    key = entry_key(request.item, request.kind)
    add_to(stock, key, request.amount)
    save_pantry(request.pantry, stock)
    emit(item_of(key) + ": " + format_amount(stock[key], request.kind) + "\n")
    return 0


def pantry(request: Request) -> int:
    stock = load_pantry(request.pantry)
    if request.format == "json":
        emit(pantry_json(stock))
    elif request.format == "markdown":
        emit(pantry_markdown(stock))
    else:
        emit(pantry_text(stock))
    return 0


def recipe_faults(book: Book, recipe: Recipe) -> list[str]:
    faults: list[str] = []
    for ingredient in recipe.ingredients:
        if ingredient.is_recipe and not book.has(ingredient.name):
            faults.append(recipe.name + ": unknown recipe " + ingredient.name)
    if contains_itself(book, recipe):
        faults.append(recipe.name + ": contains itself")
    return faults


def measure_faults(book: Book) -> list[str]:
    """Items that are measured in more than one way."""
    entries: set[str] = set()
    for recipe in book.recipes:
        for ingredient in recipe.ingredients:
            if not ingredient.is_recipe:
                entries.add(entry_key(ingredient.name, ingredient.kind))
    kinds: dict[str, list[str]] = {}
    items: list[str] = []
    for key in sorted(entries):
        item = item_of(key)
        if item not in kinds:
            kinds[item] = []
            items.append(item)
        kinds[item].append(KIND_NAMES[kind_of(key)])
    return [item + ": measured by " + " and ".join(kinds[item])
            for item in items if len(kinds[item]) > 1]


def check(request: Request) -> int:
    book = load_book(request.book)
    faults: list[str] = []
    for recipe in book.recipes:
        faults += recipe_faults(book, recipe)
    faults += measure_faults(book)
    if len(faults) == 0:
        emit("ok, " + str(len(book.recipes)) + " recipes\n")
        return 0
    for fault in faults:
        emit(fault + "\n")
    return 1


def run_checked(request: Request) -> int:
    command = request.command
    if command == "list":
        return list_recipes(request)
    if command == "show":
        return show(request)
    if command == "shop":
        return shop(request)
    if command == "cook":
        return cook(request)
    if command == "ready":
        return ready(request)
    if command == "add":
        return add(request)
    if command == "pantry":
        return pantry(request)
    return check(request)


def run_command(request: Request) -> int:
    try:
        return run_checked(request)
    except FileProblem as problem:
        emit("error " + problem.path + ":" + str(problem.line) + "\n")
        return 3
    except NotPossible as problem:
        emit(str(problem) + "\n")
        return 4
    except OSError:
        sys.stderr.write("cannot write\n")
        return 3
