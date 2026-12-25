"""Commands that only need the book: list, show, check."""
from ..amounts import KIND_NAMES
from ..model import Use, With
from ..parsing.book import read_book
from ..render import show as show_render
from ..render import to_lines
from .common import select


def list_recipes(request):
    tag = request.options.get("tag")
    lines = []
    for recipe in read_book(request.book).sorted_recipes():
        if tag is None or tag in recipe.tags:
            line = "%s (%d)" % (recipe.name, recipe.serves)
            if recipe.tags:
                line += ": " + ", ".join(recipe.tags)
            lines.append(line)
    return to_lines(lines), 0


def show(request):
    book = read_book(request.book)
    [(recipe, servings)] = select(book, request.recipes)
    return show_render.render(recipe, servings, request.format), 0


def check(request):
    book = read_book(request.book)
    faults = []
    kinds = {}
    for recipe in book.recipes:
        for part in recipe.ingredients:
            if isinstance(part, Use):
                kinds.setdefault(part.item, set()).add(part.kind)
            elif isinstance(part, With) and book.find(part.name) is None:
                faults.append(
                    "%s: unknown recipe %s" % (recipe.name, part.name))
        if book.contains_itself(recipe):
            faults.append("%s: contains itself" % recipe.name)
    for item, used in sorted(kinds.items()):
        if len(used) > 1:
            names = " and ".join(KIND_NAMES[kind] for kind in sorted(used))
            faults.append("%s: measured by %s" % (item, names))
    if faults:
        return to_lines(faults), 1
    return "ok, %d recipes\n" % len(book.recipes), 0
