"""The command line: everything wrong with it is found before files are read."""
import sys
from dataclasses import dataclass, field

from .amounts import parse_whole, split_amount
from .commands import COMMANDS
from .errors import KitchenError, UsageError
from .pantry import can_be_stored
from .text import is_name, is_tag, key, normalise

FORMATS = ("text", "markdown", "json")
FLAGS = {"all"}

# command: (options, least and most arguments; None for no limit)
SPECS = {
    "list": (("book", "tag"), 0, 0),
    "show": (("book", "format"), 1, 1),
    "shop": (("book", "pantry", "format", "aisles", "out", "all"), 1, None),
    "cook": (("book", "pantry"), 1, None),
    "ready": (("book", "pantry"), 0, 0),
    "add": (("pantry",), 2, 2),
    "pantry": (("pantry", "format"), 0, 0),
    "check": (("book",), 0, 0),
}


@dataclass
class Request:
    command: str
    options: dict = field(default_factory=dict)
    recipes: list = field(default_factory=list)  # (name, servings or None)
    addition: tuple = None  # (item, kind, value)

    @property
    def book(self):
        return self.options.get("book", "recipes.txt")

    @property
    def pantry(self):
        return self.options.get("pantry", "pantry.txt")

    @property
    def format(self):
        return self.options.get("format", "text")


def _split(words, allowed):
    options, arguments = {}, []
    words = iter(words)
    for word in words:
        if not word.startswith("--"):
            arguments.append(word)
            continue
        name = word[2:]
        if name not in allowed or name in options:
            raise UsageError("unexpected option " + word)
        if name in FLAGS:
            options[name] = True
            continue
        value = next(words, None)
        if value is None or value == "" or value.startswith("-"):
            raise UsageError("missing value for " + word)
        options[name] = value
    return options, arguments


def _recipe(argument):
    name, colon, number = normalise(argument).partition(":")
    name = name.strip()
    servings = parse_whole(number) if colon else None
    if not is_name(name) or (colon and servings is None):
        raise UsageError("not a recipe: " + argument)
    return name, servings


def _addition(amount_text, item_text):
    amount = split_amount(normalise(amount_text).split(" "))
    item = key(normalise(item_text))
    if amount is None or amount[2]:
        raise UsageError("not an amount: " + amount_text)
    kind, value, _ = amount
    if not is_name(item) or not can_be_stored(item, kind):
        raise UsageError("not an item: " + item_text)
    return item, kind, value


def parse(argv):
    if not argv or argv[0] not in SPECS:
        raise UsageError("expected one of: " + ", ".join(SPECS))
    command = argv[0]
    allowed, least, most = SPECS[command]
    options, arguments = _split(argv[1:], allowed)
    if len(arguments) < least or (most is not None and len(arguments) > most):
        raise UsageError("wrong number of arguments for " + command)
    if options.get("format", "text") not in FORMATS:
        raise UsageError("unknown format")
    if "tag" in options and not is_tag(options["tag"]):
        raise UsageError("not a tag")
    request = Request(command, options)
    if command == "add":
        request.addition = _addition(*arguments)
    else:
        request.recipes = [_recipe(argument) for argument in arguments]
    return request


def main(argv):
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape",
                           newline="\n")
    try:
        request = parse(argv)
        output, status = COMMANDS[request.command](request)
    except UsageError as error:
        print("kitchen: " + error.message, file=sys.stderr)
        return error.status
    except KitchenError as error:
        sys.stdout.write(error.message + "\n")
        return error.status
    sys.stdout.write(output)
    return status
