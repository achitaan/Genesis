"""Reads the command line; everything wrong with it is found here."""

from errors import UsageError
from recipes.amounts import Amount, parse_amount
from recipes.words import UNITS, is_name, is_tag, normalize, parse_whole

FORMATS = ["text", "markdown", "json"]
ANY_NUMBER = -1


class CommandForm:
    """The number of arguments and the options that a command takes."""

    def __init__(self, least: int, most: int, options: list[str]) -> None:
        self.least = least
        self.most = most
        self.options = options


COMMANDS: dict[str, CommandForm] = {
    "list": CommandForm(0, 0, ["--book", "--tag"]),
    "show": CommandForm(1, 1, ["--book", "--format"]),
    "shop": CommandForm(1, ANY_NUMBER, ["--book", "--pantry", "--format", "--aisles", "--out", "--all"]),
    "cook": CommandForm(1, ANY_NUMBER, ["--book", "--pantry"]),
    "ready": CommandForm(0, 0, ["--book", "--pantry"]),
    "add": CommandForm(2, 2, ["--pantry"]),
    "pantry": CommandForm(0, 0, ["--pantry", "--format"]),
    "check": CommandForm(0, 0, ["--book"]),
}


class RecipeChoice:
    """An argument RECIPE; servings is 0 if the number of the book is meant."""

    def __init__(self, name: str, servings: int) -> None:
        self.name = name
        self.servings = servings


class Request:
    """A command line that has the right form."""

    def __init__(self, command: str) -> None:
        self.command = command
        self.book = "recipes.txt"
        self.pantry = "pantry.txt"
        self.format = "text"
        self.tag = ""
        self.aisles = ""
        self.out = ""
        self.all = False
        self.choices: list[RecipeChoice] = []
        self.amount: Amount | None = None
        self.item = ""


def parse_command_line(words: list[str]) -> Request:
    if not words:
        raise UsageError("a command is missing")
    command = words[0]
    if command not in COMMANDS:
        raise UsageError("unknown command " + command)
    form = COMMANDS[command]
    request = Request(command)
    arguments: list[str] = []
    position = 1
    while position < len(words):
        word = words[position]
        position += 1
        if not word.startswith("-"):
            arguments.append(word)
            continue
        if word not in form.options:
            raise UsageError("unknown option " + word)
        if word == "--all":
            request.all = True
            continue
        if position == len(words):
            raise UsageError("no value for " + word)
        set_option(request, word, words[position])
        position += 1
    if len(arguments) < form.least:
        raise UsageError("an argument is missing")
    if form.most != ANY_NUMBER and len(arguments) > form.most:
        raise UsageError("too many arguments")
    set_arguments(request, arguments)
    return request


def set_option(request: Request, option: str, value: str) -> None:
    if value == "":
        raise UsageError("empty value for " + option)
    if option == "--book":
        request.book = value
    elif option == "--pantry":
        request.pantry = value
    elif option == "--aisles":
        request.aisles = value
    elif option == "--out":
        request.out = value
    elif option == "--tag":
        if not is_tag(value):
            raise UsageError("not a tag: " + value)
        request.tag = value
    elif option == "--format":
        if value not in FORMATS:
            raise UsageError("unknown format " + value)
        request.format = value


def set_arguments(request: Request, arguments: list[str]) -> None:
    if request.command == "add":
        request.amount = parse_amount(normalize(arguments[0]))
        request.item = parse_item(arguments[1])
        if request.amount is None:
            raise UsageError("not an amount: " + arguments[0])
        first_word = request.item.split(" ")[0]
        if request.amount.kind == "count" and first_word in UNITS:
            # "3 kg flour" in the pantry would be a mass of flour.
            raise UsageError("a count of something that starts with a unit")
    else:
        for argument in arguments:
            request.choices.append(parse_choice(argument))


def parse_item(text: str) -> str:
    item = normalize(text)
    if not is_name(item):
        raise UsageError("not an item: " + text)
    return item.lower()


def parse_choice(text: str) -> RecipeChoice:
    name = normalize(text)
    servings = 0
    colon = name.find(":")
    if colon >= 0:
        servings = parse_whole(name[colon + 1:])
        if servings == 0:
            raise UsageError("not a number of servings: " + text)
        name = name[:colon].strip()
    if not is_name(name):
        raise UsageError("not a recipe name: " + text)
    return RecipeChoice(name, servings)
