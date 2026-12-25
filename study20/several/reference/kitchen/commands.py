"""The commands; each takes the parsed options and returns lines to print."""

import planner
from amounts import BadAmount, parse_name, parse_whole, show_amount, take_amount
from book import read_book
from errors import IMPOSSIBLE, PROBLEMS, USAGE, Stop
from pantry import Pantry
from reports import REPORTS, entry_text
from textfiles import write_text


def parse_order(text):
    """Read `NAME` or `NAME:SERVINGS` from the command line."""
    name, colon, servings = text.partition(":")
    try:
        name = parse_name(" ".join(name.split()))
        return name, parse_whole(servings) if colon else None
    except BadAmount:
        raise Stop(USAGE)


def do_list(options):
    lines = []
    for recipe in read_book(options.book).by_name():
        tags = recipe.tags or []
        if options.tag is None or options.tag in tags:
            end = ": " + ", ".join(tags) if tags else ""
            lines.append(f"{recipe.name} ({recipe.serves}){end}")
    return lines


def do_show(options):
    name, servings = parse_order(options.recipe)
    recipe = read_book(options.book).find(name)
    if recipe is None:
        raise Stop(IMPOSSIBLE, [f"unknown recipe {name}"])
    return REPORTS[options.format].recipe(recipe, servings or recipe.serves)


def do_shop(options):
    orders = [parse_order(text) for text in options.recipes]
    book = read_book(options.book)
    pantry = None if options.all else Pantry(options.pantry)
    aisles = planner.read_aisles(options.aisles) if options.aisles else None
    chosen = planner.choose(book, orders)
    needed = planner.ingredients(book, chosen)
    if pantry:
        needed = pantry.shortage(needed)
    lines = REPORTS[options.format].shopping(chosen, planner.group(needed, aisles))
    if options.out is None:
        return lines
    write_text(options.out, "\n".join(lines) + "\n")
    return [f"wrote {options.out} ({len(needed)} items)"]


def do_cook(options):
    orders = [parse_order(text) for text in options.recipes]
    book, pantry = read_book(options.book), Pantry(options.pantry)
    chosen = planner.choose(book, orders)
    needed = planner.ingredients(book, chosen)
    short = planner.group(pantry.shortage(needed), None)
    if short:
        raise Stop(IMPOSSIBLE, ["missing " + entry_text(entry) for entry in short[0][1]])
    pantry.take(needed)
    pantry.save()
    return [f"cooked {recipe.name} ({servings})" for recipe, servings in chosen]


def do_ready(options):
    book, pantry = read_book(options.book), Pantry(options.pantry)
    lines = []
    for recipe in book.by_name():
        if planner.is_bad(book, recipe):
            lines.append(f"bad {recipe.name}")
            continue
        short = pantry.shortage(planner.ingredients(book, [(recipe, recipe.serves)]))
        lines.append(f"no {recipe.name} ({len(short)} missing)" if short else f"yes {recipe.name}")
    return lines


def do_add(options):
    try:
        kind, value, rest = take_amount(options.amount.split())
        item = parse_name(" ".join(options.item.split())).lower()
        if rest:
            raise BadAmount(options.amount)
    except BadAmount:
        raise Stop(USAGE)
    pantry = Pantry(options.pantry)
    pantry.add((item, kind), value)
    pantry.save()
    return [f"{item}: {show_amount(kind, pantry.amounts[item, kind])}"]


def do_pantry(options):
    return REPORTS[options.format].pantry(Pantry(options.pantry).entries())


def do_check(options):
    book = read_book(options.book)
    lines = planner.faults(book)
    if lines:
        raise Stop(PROBLEMS, lines)
    return [f"ok, {len(book.recipes)} recipes"]
