"""Reading the command line and running the command."""
from migratelib import commands
from migratelib import migration_commands
from migratelib.errors import Failure
from migratelib.parser import made_of
from migratelib.parser import parse_count

DIALECTS = ["sqlite", "postgres", "mysql"]
# The values of --format of the commands that have it; the first is the default.
STYLES = {"diff": ["text", "sql", "json"], "docs": ["markdown", "json"],
          "risks": ["text", "json"]}
TITLE_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789_"
FLAGS = ["--down", "--dry-run", "--accept"]

# The options of each command and the fewest and most arguments it takes.
COMMANDS = {
    "check": ([], 1, 1),
    "format": ([], 1, 1),
    "sql": (["--dialect"], 1, 1),
    "diff": (["--format", "--down", "--dialect"], 2, 2),
    "make": (["--dir", "--dry-run", "--dialect", "--accept"], 2, 2),
    "log": (["--dir"], 0, 0),
    "docs": (["--format"], 1, 1),
    "risks": (["--format", "--down"], 2, 2),
    "files": ([], 1, 1),
    "undo": (["--dir"], 0, 1),
    "squash": (["--dir", "--dialect"], 2, 2),
}
HIGHEST_COUNT = 9999


class Request:
    def __init__(self):
        self.arguments = []
        self.dialect = "sqlite"
        self.style = "text"
        self.folder = "migrations"
        self.down = False
        self.dry_run = False
        self.accept = False
        self.count = 1  # of the migrations that undo and squash take back


def usage_error():
    return Failure(2, [])


def set_option(command, request, name, value):
    if name == "--dialect":
        if value not in DIALECTS:
            raise usage_error()
        request.dialect = value
    elif name == "--format":
        if value not in STYLES[command]:
            raise usage_error()
        request.style = value
    else:
        if value == "":
            raise usage_error()
        request.folder = value


def read_count(text, lowest):
    """The N of `undo` and `squash`."""
    number = parse_count(text)
    if number < lowest or number > HIGHEST_COUNT:
        raise usage_error()
    return number


def parse_command_line(argv):
    if len(argv) == 0 or argv[0] not in COMMANDS:
        raise usage_error()
    command = argv[0]
    allowed, least, most = COMMANDS[command]
    request = Request()
    if command in STYLES:
        request.style = STYLES[command][0]
    index = 1
    while index < len(argv):
        argument = argv[index]
        index += 1
        if not argument.startswith("--"):
            request.arguments.append(argument)
        elif argument not in allowed:
            raise usage_error()
        elif argument in FLAGS:
            if argument == "--down":
                request.down = True
            elif argument == "--dry-run":
                request.dry_run = True
            else:
                request.accept = True
        else:
            if index >= len(argv) or argv[index].startswith("-"):
                raise usage_error()
            set_option(command, request, argument, argv[index])
            index += 1
    if len(request.arguments) < least or len(request.arguments) > most:
        raise usage_error()
    if command == "undo" and len(request.arguments) == 1:
        request.count = read_count(request.arguments[0], 1)
    if command == "squash":
        request.count = read_count(request.arguments[0], 2)
    if command == "make" or command == "squash":
        if not made_of(request.arguments[1], TITLE_CHARS):
            raise usage_error()
    return (command, request)


def dispatch(command, request):
    if command == "check":
        return commands.check(request)
    if command == "format":
        return commands.format_schema(request)
    if command == "sql":
        return commands.sql(request)
    if command == "diff":
        return commands.diff(request)
    if command == "make":
        return migration_commands.make(request)
    if command == "risks":
        return commands.risks(request)
    if command == "files":
        return commands.files(request)
    if command == "docs":
        return commands.docs(request)
    if command == "undo":
        return migration_commands.undo(request)
    if command == "squash":
        return migration_commands.squash(request)
    return migration_commands.log(request)


def run(argv):
    status = 0
    try:
        command, request = parse_command_line(argv)
        lines = dispatch(command, request)
    except Failure as failure:
        status = failure.status
        lines = failure.lines
    for line in lines:
        print(line)
    return status
