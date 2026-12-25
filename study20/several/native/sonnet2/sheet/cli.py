"""Reads and checks the command line."""
from address import is_area, is_cell

FORMATS = ["grid", "csv", "json"]


class UsageError(Exception):
    """The command line is wrong."""


class Request:
    """A checked command line; `arguments` are those after FILE."""

    def __init__(self, command: str):
        self.command = command
        self.path = ""
        self.arguments: list[str] = []
        self.area = ""
        self.format = "grid"
        self.formulas = False
        self.out = ""
        self.has_out = False


def take_option(request: Request, words: list[str], index: int) -> int:
    """Takes the option at index; returns the index after it."""
    option = words[index]
    if request.command != "calc":
        raise UsageError("unknown option " + option)
    if option == "--formulas":
        request.formulas = True
        return index + 1
    if option not in ["--range", "--format", "--out"]:
        raise UsageError("unknown option " + option)
    if index + 1 >= len(words):
        raise UsageError("missing value of " + option)
    value = words[index + 1]
    if option == "--range":
        if not is_area(value):
            raise UsageError("bad area " + value)
        request.area = value
    elif option == "--format":
        if value not in FORMATS:
            raise UsageError("bad format " + value)
        request.format = value
    else:
        request.out = value
        request.has_out = True
    return index + 2


def check_arguments(request: Request) -> None:
    command = request.command
    arguments = request.arguments
    count = len(arguments)
    if command == "calc" or command == "check":
        if count != 0:
            raise UsageError("surplus argument")
    elif command == "copy":
        if count != 2 or not is_area(arguments[0]) or not is_cell(arguments[1]):
            raise UsageError("copy needs an area and a cell")
    else:
        if count == 0:
            raise UsageError("missing argument")
        for argument in arguments:
            if command == "get" and not is_cell(argument):
                raise UsageError("bad cell " + argument)
            if command == "set":
                equals = argument.find("=")
                if equals < 0 or not is_cell(argument[:equals]):
                    raise UsageError("bad assignment " + argument)


def parse_command_line(words: list[str]) -> Request:
    if len(words) == 0 or words[0] not in ["calc", "get", "set", "copy", "check"]:
        raise UsageError("unknown or missing command")
    request = Request(words[0])
    positional: list[str] = []
    index = 1
    while index < len(words):
        word = words[index]
        if word.startswith("-"):
            index = take_option(request, words, index)
        else:
            positional.append(word)
            index += 1
    if len(positional) == 0:
        raise UsageError("missing file")
    request.path = positional[0]
    request.arguments = positional[1:]
    check_arguments(request)
    return request
