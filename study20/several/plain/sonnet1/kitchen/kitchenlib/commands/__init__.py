"""The commands.

Each takes the parsed request and returns (stdout text, exit status).
"""
from . import books, pantry, shopping

COMMANDS = {
    "list": books.list_recipes,
    "show": books.show,
    "check": books.check,
    "shop": shopping.shop,
    "cook": shopping.cook,
    "ready": shopping.ready,
    "add": pantry.add,
    "pantry": pantry.show_pantry,
}
