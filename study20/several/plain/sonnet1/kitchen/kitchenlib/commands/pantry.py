"""Commands on the pantry alone: add, pantry."""
from .. import stock
from ..amounts import format_amount
from ..pantry import read_pantry, write_pantry
from ..render import pantry as pantry_render


def add(request):
    item, kind, value = request.addition
    content = read_pantry(request.pantry)
    content[item, kind] += value
    write_pantry(request.pantry, content)
    return "%s: %s\n" % (item, format_amount(kind, content[item, kind])), 0


def show_pantry(request):
    entries = stock.entries(read_pantry(request.pantry))
    return pantry_render.render(entries, request.format), 0
