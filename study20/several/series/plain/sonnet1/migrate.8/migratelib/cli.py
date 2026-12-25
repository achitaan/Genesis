"""Reading the command line and running the command."""
from migratelib import commands
from migratelib.errors import Failure
from migratelib.parser import made_of
from migratelib.parser import parse_count

DIALECTS = ["sqlite", "postgres", "mysql"]
TITLE_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789_"
FLAGS = ["--down", "--dry-run", "--accept"]

# The options of each command, and the names of its arguments. A name in
# brackets may be left out.
COMMANDS = {
    "check": ([], ["FILE"]),
    "format": ([], ["FILE"]),
    "files": ([], ["FILE"]),
    "docs": (["--format"], ["FILE"]),
    "sql": (["--dialect"], ["FILE"]),
    "diff": (["--format", "--down", "--dialect"], ["OLD", "NEW"]),
    "risks": (["--format", "--down"], ["OLD", "NEW"]),
    "make": (["--dir", "--dry-run", "--dialect", "--accept"], ["FILE", "TITLE"]),
    "undo": (["--dir"], ["[N]"]),
    "squash": (["--dir", "--dialect"], ["N", "TITLE"]),
    "log": (["--dir"], []),
}

HANDLERS = {
    "check": commands.check,
    "format": commands.format_schema,
    "files": commands.files,
    "docs": commands.docs,
    "sql": commands.sql,
    "diff": commands.diff,
    "risks": commands.risks,
    "make": commands.make,
    "undo": commands.undo,
    "squash": commands.squash,
    "log": commands.log,
}

# The least N that a command with one takes.
LEAST_COUNT = {"undo": 1, "squash": 2}
HIGHEST_COUNT = 9999

# The values of --format for each command that has it; the first is the default.
FORMATS = {
    "docs": ["markdown", "json"],
    "diff": ["text", "sql", "json"],
    "risks": ["text", "json"],
}


class Request:
    def __init__(self, command):
        self.arguments = []
        self.dialect = "sqlite"
        self.style = FORMATS[command][0] if command in FORMATS else None
        self.folder = "migrations"
        self.down = False
        self.dry_run = False
        self.accept = False
        self.count = 1  # N of undo and squash


def usage_error():
    return Failure(2, [])


def set_option(command, request, name, value):
    if name == "--dialect":
        if value not in DIALECTS:
            raise usage_error()
        request.dialect = value
    elif name == "--format":
        if value not in FORMATS[command]:
            raise usage_error()
        request.style = value
    else:
        if value == "":
            raise usage_error()
        request.folder = value


def read_count(text, least):
    """A number N without leading zeros."""
    number = parse_count(text)
    if number < least or number > HIGHEST_COUNT:
        raise usage_error()
    return number


def check_arguments(command, request, wanted):
    needed = [name for name in wanted if not name.startswith("[")]
    if not len(needed) <= len(request.arguments) <= len(wanted):
        raise usage_error()
    for name, value in zip(wanted, request.arguments):
        if name == "TITLE" and not made_of(value, TITLE_CHARS):
            raise usage_error()
        if name in ("N", "[N]"):
            request.count = read_count(value, LEAST_COUNT[command])


def parse_command_line(argv):
    if len(argv) == 0 or argv[0] not in COMMANDS:
        raise usage_error()
    command = argv[0]
    allowed, wanted = COMMANDS[command]
    request = Request(command)
    index = 1
    while index < len(argv):
        argument = argv[index]
        index += 1
        if not argument.startswith("--"):
            request.arguments.append(argument)
        elif argument not in allowed:
            raise usage_error()
        elif argument in FLAGS:
            # --dry-run sets dry_run, and so on.
            setattr(request, argument[2:].replace("-", "_"), True)
        else:
            if index >= len(argv) or argv[index].startswith("-"):
                raise usage_error()
            set_option(command, request, argument, argv[index])
            index += 1
    check_arguments(command, request, wanted)
    return (command, request)


def run(argv):
    status = 0
    try:
        command, request = parse_command_line(argv)
        lines = HANDLERS[command](request)
    except Failure as failure:
        status = failure.status
        lines = failure.lines
    for line in lines:
        print(line)
    return status
