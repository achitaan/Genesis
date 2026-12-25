"""Reads the command line and starts the command."""

import sys

import commands
from amounts import COUNT, MASS_UNITS, VOLUME_UNITS, Amount, parse_amount
from arguments import Arguments, split_arguments
from commands import NOT_POSSIBLE, Wanted
from errors import FileError, UnusableRecipe, UsageError
from words import FormError, is_tag, normalize, parse_name, parse_whole_number

WRONG_USAGE = 2
WRONG_FILE = 3

FORMATS = ["text", "markdown", "json"]
DEFAULT_BOOK = "recipes.txt"
DEFAULT_PANTRY = "pantry.txt"

# The options with a value of each command.
OPTIONS = {
    "list": ["--book", "--tag"],
    "show": ["--book", "--format"],
    "shop": ["--book", "--pantry", "--format", "--aisles", "--out"],
    "cook": ["--book", "--pantry"],
    "ready": ["--book", "--pantry"],
    "add": ["--pantry"],
    "pantry": ["--pantry", "--format"],
    "check": ["--book"],
}


def _parse_wanted(text: str) -> Wanted:
    """RECIPE, that is `NAME` or `NAME:N`."""
    name, colon, servings = normalize(text).partition(":")
    number = parse_whole_number(servings) if colon else 0
    return Wanted(parse_name(name.strip()), number)


def _parse_new_item(amount: Amount, text: str) -> str:
    """The ITEM of `add`.

    After a number without a unit it cannot start with the name of a unit,
    because the line in the pantry file would mean something else.
    """
    item = parse_name(normalize(text)).lower()
    first_word = item.split(" ")[0]
    if amount.kind == COUNT and (first_word in MASS_UNITS or first_word in VOLUME_UNITS):
        raise UsageError(f"{item!r} starts with a unit")
    return item


def _format_option(arguments: Arguments) -> str:
    form = arguments.options.get("--format", "text")
    if form not in FORMATS:
        raise UsageError(f"unknown format {form}")
    return form


def _expect_count(words: list[str], count: int) -> None:
    if len(words) != count:
        raise UsageError(f"{count} arguments expected")


def _run_list(book: str, arguments: Arguments) -> int:
    _expect_count(arguments.positional, 0)
    tag = arguments.options.get("--tag", "")
    if "--tag" in arguments.options and not is_tag(tag):
        raise UsageError(f"{tag!r} is not a tag")
    return commands.list_recipes(book, tag)


def _run_with_recipes(command: str, book: str, pantry: str, arguments: Arguments) -> int:
    """The commands show, shop and cook."""
    wanted = [_parse_wanted(text) for text in arguments.positional]
    if not wanted:
        raise UsageError("a recipe is missing")
    if command == "cook":
        return commands.cook(wanted, book, pantry)
    form = _format_option(arguments)
    if command == "show":
        _expect_count(arguments.positional, 1)
        return commands.show(wanted[0], book, form)
    aisles = arguments.options.get("--aisles", "")
    out = arguments.options.get("--out", "")
    used_pantry = "" if "--all" in arguments.flags else pantry
    return commands.shop(wanted, book, used_pantry, aisles, form, out)


def _run_add(pantry: str, arguments: Arguments) -> int:
    _expect_count(arguments.positional, 2)
    amount = parse_amount(normalize(arguments.positional[0]))
    item = _parse_new_item(amount, arguments.positional[1])
    return commands.add(amount, item, pantry)


def _run_command(words: list[str]) -> int:
    if not words or words[0] not in OPTIONS:
        raise UsageError("unknown or missing command")
    command = words[0]
    flags = ["--all"] if command == "shop" else []
    arguments = split_arguments(words[1:], OPTIONS[command], flags)
    book = arguments.options.get("--book", DEFAULT_BOOK)
    pantry = arguments.options.get("--pantry", DEFAULT_PANTRY)
    if command == "list":
        return _run_list(book, arguments)
    if command in ("show", "shop", "cook"):
        return _run_with_recipes(command, book, pantry, arguments)
    if command == "add":
        return _run_add(pantry, arguments)
    _expect_count(arguments.positional, 0)
    if command == "ready":
        return commands.ready(book, pantry)
    if command == "pantry":
        return commands.pantry(pantry, _format_option(arguments))
    return commands.check(book)


def run(words: list[str]) -> int:
    """Runs the program with these arguments and returns its exit status."""
    try:
        return _run_command(words)
    except (UsageError, FormError) as error:
        print(f"wrong usage: {error}", file=sys.stderr)
        return WRONG_USAGE
    except FileError as error:
        print(error)
        return WRONG_FILE
    except UnusableRecipe as error:
        print(error)
        return NOT_POSSIBLE
