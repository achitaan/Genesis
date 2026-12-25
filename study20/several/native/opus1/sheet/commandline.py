"""Reads the command line; everything wrong with it is found here."""

from cells.positions import Area, Position, parse_area, parse_cell
from errors import UsageError

FORMATS = ["grid", "csv", "json"]
ANY_NUMBER = -1


class CommandForm:
    """The number of arguments and the options that a command takes."""

    def __init__(self, least: int, most: int, options: list[str]) -> None:
        self.least = least
        self.most = most
        self.options = options


COMMANDS: dict[str, CommandForm] = {
    "calc": CommandForm(1, 1, ["--range", "--format", "--formulas", "--out"]),
    "get": CommandForm(2, ANY_NUMBER, []),
    "set": CommandForm(2, ANY_NUMBER, []),
    "copy": CommandForm(3, 3, []),
    "check": CommandForm(1, 1, []),
}


class Setting:
    """A CELL=CONTENT; an empty content removes the cell."""

    def __init__(self, cell: Position, content: str) -> None:
        self.cell = cell
        self.content = content


class Request:
    """A command line that has the right form."""

    def __init__(self, command: str) -> None:
        self.command = command
        self.path = ""
        self.cells: list[Position] = []  # for copy, the target
        self.settings: list[Setting] = []
        self.area: Area | None = None  # what to show or to copy
        self.format = "grid"
        self.formulas = False
        self.out = ""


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
        if word == "--formulas":
            request.formulas = True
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
    if option == "--range":
        request.area = required_area(value)
    elif option == "--format":
        if value not in FORMATS:
            raise UsageError("unknown format " + value)
        request.format = value
    elif option == "--out":
        if value == "":
            raise UsageError("empty value for --out")
        request.out = value


def set_arguments(request: Request, arguments: list[str]) -> None:
    request.path = arguments[0]
    if request.command == "get":
        request.cells = [required_cell(argument) for argument in arguments[1:]]
    elif request.command == "set":
        request.settings = [parse_setting(argument) for argument in arguments[1:]]
    elif request.command == "copy":
        request.area = required_area(arguments[1])
        request.cells = [required_cell(arguments[2])]


def required_area(text: str) -> Area:
    area = parse_area(text)
    if area is None:
        raise UsageError("not an area: " + text)
    return area


def required_cell(text: str) -> Position:
    cell = parse_cell(text)
    if cell is None:
        raise UsageError("not a cell: " + text)
    return cell


def parse_setting(argument: str) -> Setting:
    sign = argument.find("=")
    if sign < 0:
        raise UsageError("not of the form CELL=CONTENT: " + argument)
    return Setting(required_cell(argument[:sign]), argument[sign + 1:].strip())
