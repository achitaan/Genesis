"""Reads and checks the command line."""
from fractions import Fraction

from data.amounts import COUNT, read_amount
from data.words import is_name, is_tag, is_whole, normalize

COMMANDS = ["list", "show", "shop", "cook", "ready", "add", "pantry", "check"]


class UsageError(Exception):
    """The command line is wrong."""


class Wanted:
    """A RECIPE argument; servings 0 means the number in the book."""

    def __init__(self, name: str, servings: int):
        self.name = name
        self.servings = servings


class Request:
    def __init__(self, command: str):
        self.command = command
        self.book = "recipes.txt"
        self.pantry = "pantry.txt"
        self.format = "text"
        self.tag = ""
        self.aisles = ""
        self.has_aisles = False
        self.out = ""
        self.has_out = False
        self.everything = False
        self.recipes: list[Wanted] = []
        self.amount = Fraction(0)
        self.kind = COUNT
        self.item = ""


def allowed_options(command: str) -> list[str]:
    if command == "list":
        return ["--book", "--tag"]
    if command == "show":
        return ["--book", "--format"]
    if command == "shop":
        return ["--book", "--pantry", "--format", "--aisles", "--out", "--all"]
    if command == "cook" or command == "ready":
        return ["--book", "--pantry"]
    if command == "add":
        return ["--pantry"]
    if command == "pantry":
        return ["--pantry", "--format"]
    return ["--book"]


def set_option(request: Request, option: str, value: str) -> None:
    if option == "--book":
        request.book = value
    elif option == "--pantry":
        request.pantry = value
    elif option == "--tag":
        if not is_tag(value):
            raise UsageError("bad tag")
        request.tag = value
    elif option == "--format":
        if value not in ["text", "markdown", "json"]:
            raise UsageError("unknown format")
        request.format = value
    elif option == "--aisles":
        request.aisles = value
        request.has_aisles = True
    else:
        request.out = value
        request.has_out = True


def read_wanted(argument: str) -> Wanted:
    text = normalize(argument)
    servings = 0
    colon = text.rfind(":")
    if colon >= 0:
        number = text[colon + 1:]
        if not is_whole(number):
            raise UsageError("bad number of servings")
        servings = int(number)
        text = text[:colon].strip()
    if not is_name(text):
        raise UsageError("bad recipe name")
    return Wanted(text, servings)


def read_addition(request: Request, amount_text: str, item_text: str) -> None:
    words = normalize(amount_text).split(" ")
    amount = read_amount(words)
    item = normalize(item_text)
    if amount.used == 0 or amount.used != len(words) or not is_name(item):
        raise UsageError("bad amount or item")
    request.amount = amount.value
    request.kind = amount.kind
    request.item = item


def read_arguments(request: Request, arguments: list[str]) -> None:
    command = request.command
    count = len(arguments)
    if command == "show":
        fits = count == 1
    elif command == "shop" or command == "cook":
        fits = count >= 1
    elif command == "add":
        fits = count == 2
    else:
        fits = count == 0
    if not fits:
        raise UsageError("wrong number of arguments")
    if command == "add":
        read_addition(request, arguments[0], arguments[1])
    else:
        request.recipes = [read_wanted(argument) for argument in arguments]


def parse_command_line(words: list[str]) -> Request:
    if len(words) == 0 or words[0] not in COMMANDS:
        raise UsageError("unknown or missing command")
    request = Request(words[0])
    allowed = allowed_options(request.command)
    arguments: list[str] = []
    index = 1
    while index < len(words):
        word = words[index]
        if not word.startswith("-"):
            arguments.append(word)
        elif word not in allowed:
            raise UsageError("unknown option " + word)
        elif word == "--all":
            request.everything = True
        else:
            if index + 1 >= len(words):
                raise UsageError("missing value of " + word)
            index += 1
            set_option(request, word, words[index])
        index += 1
    read_arguments(request, arguments)
    return request
