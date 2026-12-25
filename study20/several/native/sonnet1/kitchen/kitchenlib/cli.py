"""Reading the command line and running the command."""
from kitchenlib import amounts
from kitchenlib import commands
from kitchenlib import words
from kitchenlib.errors import Failure
from kitchenlib.errors import usage_error

STYLES = ["text", "markdown", "json"]

# The options of each command and how many arguments it takes (-1: one or more).
COMMANDS = {
    "list": (["--book", "--tag"], 0),
    "show": (["--book", "--format"], 1),
    "shop": (["--book", "--pantry", "--format", "--aisles", "--out", "--all"], -1),
    "cook": (["--book", "--pantry"], -1),
    "ready": (["--book", "--pantry"], 0),
    "add": (["--pantry"], 2),
    "pantry": (["--pantry", "--format"], 0),
    "check": (["--book"], 0),
}


class Wanted:
    """A RECIPE argument."""

    def __init__(self, name, servings):
        self.name = name
        self.servings = servings


class Request:
    def __init__(self):
        self.book = "recipes.txt"
        self.pantry = "pantry.txt"
        self.style = "text"
        self.tag = None
        self.aisles = None
        self.out = None
        self.take_all = False
        self.recipes = []
        self.amount = None
        self.item = ""


def set_option(request, name, value):
    if name == "--book":
        request.book = value
    elif name == "--pantry":
        request.pantry = value
    elif name == "--aisles":
        request.aisles = value
    elif name == "--out":
        request.out = value
    elif name == "--tag":
        if not words.is_tag(value):
            raise usage_error()
        request.tag = value
    elif name == "--format":
        if value not in STYLES:
            raise usage_error()
        request.style = value


def parse_wanted(text):
    pieces = words.normalize(text).split(":")
    if len(pieces) > 2:
        raise usage_error()
    name = pieces[0].strip()
    if not words.is_name(name):
        raise usage_error()
    servings = None
    if len(pieces) == 2:
        servings = words.parse_whole(pieces[1])
        if servings is None:
            raise usage_error()
    return Wanted(name, servings)


def split_arguments(request, allowed, argv):
    """Apply the options to the request and return the other arguments."""
    positional = []
    index = 0
    while index < len(argv):
        argument = argv[index]
        index += 1
        if not argument.startswith("--"):
            positional.append(argument)
        elif argument not in allowed:
            raise usage_error()
        elif argument == "--all":
            request.take_all = True
        else:
            if index >= len(argv) or argv[index].startswith("-"):
                raise usage_error()
            set_option(request, argument, argv[index])
            index += 1
    return positional


def parse_command_line(argv):
    if len(argv) == 0 or argv[0] not in COMMANDS:
        raise usage_error()
    command = argv[0]
    allowed, wanted = COMMANDS[command]
    request = Request()
    positional = split_arguments(request, allowed, argv[1:])
    if wanted == -1:
        if len(positional) == 0:
            raise usage_error()
    elif len(positional) != wanted:
        raise usage_error()
    if command == "add":
        amount = amounts.parse_amount(positional[0])
        item = words.normalize(positional[1])
        if amount is None or not words.is_name(item):
            raise usage_error()
        request.amount = amount
        request.item = item
    else:
        request.recipes = [parse_wanted(text) for text in positional]
    return (command, request)


def dispatch(command, request):
    if command == "list":
        return commands.list_recipes(request)
    if command == "show":
        return commands.show(request)
    if command == "shop":
        return commands.shop(request)
    if command == "cook":
        return commands.cook(request)
    if command == "ready":
        return commands.ready(request)
    if command == "add":
        return commands.add(request)
    if command == "pantry":
        return commands.show_pantry(request)
    return commands.check(request)


def run(argv):
    try:
        command, request = parse_command_line(argv)
        lines, status = dispatch(command, request)
    except Failure as failure:
        if failure.message != "":
            print(failure.message)
        return failure.status
    for line in lines:
        print(line)
    return status
