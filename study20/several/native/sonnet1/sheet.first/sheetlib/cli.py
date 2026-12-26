"""Reading the command line and running the command."""
from sheetlib import commands
from sheetlib.address import parse_area
from sheetlib.address import parse_cell
from sheetlib.errors import Failure
from sheetlib.errors import usage_error

STYLES = ["grid", "csv", "json"]
COMMANDS = ["calc", "get", "set", "copy", "check"]
CALC_OPTIONS = ["--range", "--format", "--formulas", "--out"]


class Request:
    def __init__(self):
        self.path = ""
        self.area = None
        self.style = "grid"
        self.formulas = False
        self.out = None
        self.cells = []
        self.contents = []


def set_option(request, name, value):
    if name == "--range":
        request.area = parse_area(value)
        if request.area is None:
            raise usage_error()
    elif name == "--format":
        if value not in STYLES:
            raise usage_error()
        request.style = value
    else:
        request.out = value


def split_arguments(request, command, argv):
    """Apply the options to the request and return the other arguments."""
    positional = []
    index = 0
    while index < len(argv):
        argument = argv[index]
        index += 1
        if not argument.startswith("--"):
            positional.append(argument)
        elif command != "calc" or argument not in CALC_OPTIONS:
            raise usage_error()
        elif argument == "--formulas":
            request.formulas = True
        else:
            if index >= len(argv) or argv[index].startswith("-"):
                raise usage_error()
            set_option(request, argument, argv[index])
            index += 1
    return positional


def required_cell(text):
    cell = parse_cell(text)
    if cell == -1:
        raise usage_error()
    return cell


def parse_command_line(argv):
    if len(argv) == 0 or argv[0] not in COMMANDS:
        raise usage_error()
    command = argv[0]
    request = Request()
    positional = split_arguments(request, command, argv[1:])
    if len(positional) == 0:
        raise usage_error()
    request.path = positional[0]
    rest = positional[1:]
    if command == "calc" or command == "check":
        if len(rest) != 0:
            raise usage_error()
    elif command == "get":
        request.cells = [required_cell(text) for text in rest]
    elif command == "set":
        for text in rest:
            pieces = text.split("=", 1)
            if len(pieces) != 2:
                raise usage_error()
            request.cells.append(required_cell(pieces[0]))
            request.contents.append(pieces[1].strip())
    else:
        if len(rest) != 2:
            raise usage_error()
        request.area = parse_area(rest[0])
        if request.area is None:
            raise usage_error()
        request.cells = [required_cell(rest[1])]
    if (command == "get" or command == "set") and len(rest) == 0:
        raise usage_error()
    return (command, request)


def dispatch(command, request):
    if command == "calc":
        return commands.calc(request)
    if command == "get":
        return commands.get(request)
    if command == "set":
        return commands.set_cells(request)
    if command == "copy":
        return commands.copy(request)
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
