"""Command line handling: everything about usage is checked before files."""
import sys

from . import commands
from .amounts import Ingredient, can_be_written, parse_amount
from .errors import Failure
from .words import normalize, parse_name, parse_tag, parse_whole

_FORMATS = ("text", "markdown", "json")
_FLAGS = ("--all",)


class UsageError(Exception):
    pass


def parse_request(text):
    """RECIPE -> (name, servings or None)."""
    name, colon, number = normalize(text).partition(":")
    name = parse_name(name.strip())
    return name, parse_whole(number) if colon else None


def parse_addition(amount_text, item_text):
    amount = parse_amount(normalize(amount_text))
    item = parse_name(normalize(item_text)).lower()
    ingredient = Ingredient(amount, item)
    if not can_be_written(ingredient):
        raise ValueError("a count of an item that starts with a unit")
    return ingredient


def _book(options):
    return options.get("--book", "recipes.txt")


def _pantry(options):
    return options.get("--pantry", "pantry.txt")


def _format(options):
    value = options.get("--format", "text")
    if value not in _FORMATS:
        raise UsageError(f"unknown format {value}")
    return value


def _list(args, options):
    tag = options.get("--tag")
    if tag is not None:
        parse_tag(tag)
    return lambda: commands.list_recipes(_book(options), tag)


def _show(args, options):
    request = parse_request(args[0])
    output_format = _format(options)
    return lambda: commands.show_recipe(_book(options), request, output_format)


def _shop(args, options):
    requests = [parse_request(arg) for arg in args]
    output_format = _format(options)
    return lambda: commands.shopping(
        _book(options), _pantry(options), requests, output_format,
        options.get("--aisles"), options.get("--out"), "--all" in options)


def _cook(args, options):
    requests = [parse_request(arg) for arg in args]
    return lambda: commands.cook(_book(options), _pantry(options), requests)


def _ready(args, options):
    return lambda: commands.ready(_book(options), _pantry(options))


def _add(args, options):
    ingredient = parse_addition(*args)
    return lambda: commands.add(_pantry(options), ingredient)


def _show_pantry(args, options):
    output_format = _format(options)
    return lambda: commands.show_pantry(_pantry(options), output_format)


def _check(args, options):
    return lambda: commands.check(_book(options))


# name: (builder, least arguments, most arguments, options)
_COMMANDS = {
    "list": (_list, 0, 0, ("--book", "--tag")),
    "show": (_show, 1, 1, ("--book", "--format")),
    "shop": (_shop, 1, None,
             ("--book", "--pantry", "--format", "--aisles", "--out", "--all")),
    "cook": (_cook, 1, None, ("--book", "--pantry")),
    "ready": (_ready, 0, 0, ("--book", "--pantry")),
    "add": (_add, 2, 2, ("--pantry",)),
    "pantry": (_show_pantry, 0, 0, ("--pantry", "--format")),
    "check": (_check, 0, 0, ("--book",)),
}


def parse_command(argv):
    """A function that runs the command line and returns its output."""
    if not argv or argv[0] not in _COMMANDS:
        raise UsageError("unknown or missing command")
    build, least, most, allowed = _COMMANDS[argv[0]]
    args, options = [], {}
    words = iter(argv[1:])
    for word in words:
        if not word.startswith("-"):
            args.append(word)
        elif word not in allowed:
            raise UsageError(f"unknown option {word}")
        elif word in _FLAGS:
            options[word] = True
        else:
            value = next(words, None)
            if value is None or value.startswith("-"):
                raise UsageError(f"{word} needs a value")
            options[word] = value
    if len(args) < least or (most is not None and len(args) > most):
        raise UsageError("wrong number of arguments")
    try:
        return build(args, options)
    except ValueError as failure:
        raise UsageError(str(failure)) from None


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    try:
        run = parse_command(argv)
    except UsageError as failure:
        print(f"usage error: {failure}", file=sys.stderr)
        return 2
    try:
        sys.stdout.write(run())
    except Failure as failure:
        for line in failure.lines:
            print(line)
        return failure.status
    return 0
