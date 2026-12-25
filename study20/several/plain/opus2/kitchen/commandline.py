"""The command line: every command becomes a request that has been checked."""

from dataclasses import dataclass

from arguments import split_words
from errors import UsageError
from files.bookfile import parse_tag
from measures.amounts import Amount, parse_amount
from measures.words import parse_item, parse_name, parse_whole_number, single_spaced
from reports.pantry import PANTRY_FORMATS
from reports.recipe import RECIPE_FORMATS
from reports.shopping import SHOPPING_FORMATS

DEFAULT_BOOK = "recipes.txt"
DEFAULT_PANTRY = "pantry.txt"


@dataclass(frozen=True)
class WantedRecipe:
    name: str  # as given
    servings: int | None  # None: as many as in the book


@dataclass
class ListRequest:
    book: str
    tag: str | None


@dataclass
class ShowRequest:
    wanted: WantedRecipe
    book: str
    format: str


@dataclass
class ShopRequest:
    wanted: list
    book: str
    pantry: str | None  # None: buy everything
    aisles: str | None
    format: str
    out: str | None


@dataclass
class CookRequest:
    wanted: list
    book: str
    pantry: str


@dataclass
class ReadyRequest:
    book: str
    pantry: str


@dataclass
class AddRequest:
    amount: Amount
    item: str
    pantry: str


@dataclass
class PantryRequest:
    pantry: str
    format: str


@dataclass
class CheckRequest:
    book: str


def parse_command_line(words):
    if not words:
        raise UsageError("a command is missing")
    command, *rest = words
    if command not in _COMMANDS:
        raise UsageError(f"unknown command {command}")
    build, valued_options, flags = _COMMANDS[command]
    arguments, options = split_words(rest, valued_options, flags)
    try:
        return build(arguments, options)
    except ValueError as error:
        raise UsageError(str(error)) from None


def _list(arguments, options):
    _expect(not arguments, "list has no arguments")
    tag = parse_tag(options["--tag"]) if "--tag" in options else None
    return ListRequest(_book(options), tag)


def _show(arguments, options):
    _expect(len(arguments) == 1, "show RECIPE")
    return ShowRequest(_wanted(arguments[0]), _book(options), _format(options, RECIPE_FORMATS))


def _shop(arguments, options):
    _expect(arguments, "shop RECIPE...")
    return ShopRequest(
        wanted=[_wanted(argument) for argument in arguments],
        book=_book(options),
        pantry=None if "--all" in options else _pantry(options),
        aisles=options.get("--aisles"),
        format=_format(options, SHOPPING_FORMATS),
        out=options.get("--out"),
    )


def _cook(arguments, options):
    _expect(arguments, "cook RECIPE...")
    return CookRequest([_wanted(argument) for argument in arguments], _book(options), _pantry(options))


def _ready(arguments, options):
    _expect(not arguments, "ready has no arguments")
    return ReadyRequest(_book(options), _pantry(options))


def _add(arguments, options):
    _expect(len(arguments) == 2, "add AMOUNT ITEM")
    amount, item = map(single_spaced, arguments)
    return AddRequest(parse_amount(amount), parse_item(item), _pantry(options))


def _show_pantry(arguments, options):
    _expect(not arguments, "pantry has no arguments")
    return PantryRequest(_pantry(options), _format(options, PANTRY_FORMATS))


def _check(arguments, options):
    _expect(not arguments, "check has no arguments")
    return CheckRequest(_book(options))


# For each command how its request is built, its options with a value, and those without.
_COMMANDS = {
    "list": (_list, ("--book", "--tag"), ()),
    "show": (_show, ("--book", "--format"), ()),
    "shop": (_shop, ("--book", "--pantry", "--format", "--aisles", "--out"), ("--all",)),
    "cook": (_cook, ("--book", "--pantry"), ()),
    "ready": (_ready, ("--book", "--pantry"), ()),
    "add": (_add, ("--pantry",), ()),
    "pantry": (_show_pantry, ("--pantry", "--format"), ()),
    "check": (_check, ("--book",), ()),
}


def _expect(condition, usage):
    if not condition:
        raise UsageError(usage)


def _book(options):
    return options.get("--book", DEFAULT_BOOK)


def _pantry(options):
    return options.get("--pantry", DEFAULT_PANTRY)


def _format(options, formats):
    name = options.get("--format", "text")
    _expect(name in formats, f"--format {'|'.join(formats)}")
    return name


def _wanted(argument):
    """Read `NAME` or `NAME:N`."""
    name, colon, servings = single_spaced(argument).partition(":")
    return WantedRecipe(parse_name(name.strip(" ")), parse_whole_number(servings) if colon else None)
