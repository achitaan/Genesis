"""Commands that compare recipes with the pantry: shop, cook, ready."""
from .. import stock
from ..amounts import format_entry
from ..pantry import read_pantry, write_pantry, write_text
from ..parsing.aisles import read_aisles
from ..parsing.book import read_book
from ..render import shop as shop_render
from ..render import to_lines
from .common import select


def _total(book, chosen):
    total = stock.new_stock()
    for recipe, servings in chosen:
        stock.add(total, book.needs(recipe, servings))
    return total


def shop(request):
    book = read_book(request.book)
    have = {} if "all" in request.options else read_pantry(request.pantry)
    aisles_path = request.options.get("aisles")
    aisles = None if aisles_path is None else read_aisles(aisles_path)
    chosen = select(book, request.recipes, reject_bad=True)
    entries = stock.entries(stock.missing(_total(book, chosen), have))
    text = shop_render.render(
        [(recipe.name, servings) for recipe, servings in chosen],
        entries, aisles, request.format)
    out = request.options.get("out")
    if out is None:
        return text, 0
    write_text(out, text)
    return "wrote %s (%d items)\n" % (out, len(entries)), 0


def cook(request):
    book = read_book(request.book)
    have = read_pantry(request.pantry)
    chosen = select(book, request.recipes, reject_bad=True)
    needed = _total(book, chosen)
    short = stock.entries(stock.missing(needed, have))
    if short:
        return to_lines("missing " + format_entry(*e) for e in short), 4
    stock.add(have, needed, -1)
    write_pantry(request.pantry, have)
    return to_lines("cooked %s (%d)" % (recipe.name, servings)
                    for recipe, servings in chosen), 0


def ready(request):
    book = read_book(request.book)
    have = read_pantry(request.pantry)
    lines = []
    for recipe in book.sorted_recipes():
        if book.is_bad(recipe):
            lines.append("bad " + recipe.name)
            continue
        short = stock.missing(book.needs(recipe, recipe.serves), have)
        if short:
            lines.append("no %s (%d missing)" % (recipe.name, len(short)))
        else:
            lines.append("yes " + recipe.name)
    return to_lines(lines), 0
