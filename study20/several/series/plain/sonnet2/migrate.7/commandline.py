"""Reads the command line; everything wrong with it is found here."""

from errors import UsageError
from schema.words import DIGITS, LETTERS, consists_of, is_whole

DIALECTS = ["sqlite", "postgres", "mysql"]
FLAGS = ["--down", "--dry-run", "--accept"]


class CommandForm:
    """The numbers of arguments and the options that a command takes."""

    def __init__(
        self,
        arguments: int,
        options: list[str],
        formats: list[str] | None = None,
        optional: int = 0,
    ) -> None:
        self.arguments = arguments
        self.optional = optional  # how many more may follow
        self.options = options
        self.formats = formats or []  # the first one is the default


COMMANDS: dict[str, CommandForm] = {
    "check": CommandForm(1, []),
    "files": CommandForm(1, []),
    "format": CommandForm(1, []),
    "sql": CommandForm(1, ["--dialect"]),
    "diff": CommandForm(2, ["--format", "--down", "--dialect"], ["text", "sql", "json"]),
    "docs": CommandForm(1, ["--format"], ["markdown", "json"]),
    "make": CommandForm(2, ["--dir", "--dry-run", "--dialect", "--accept"]),
    "risks": CommandForm(2, ["--format", "--down"], ["text", "json"]),
    "log": CommandForm(0, ["--dir"]),
    "undo": CommandForm(0, ["--dir"], optional=1),
    "squash": CommandForm(2, ["--dir", "--dialect"]),
}


class Request:
    """A command line that has the right form."""

    def __init__(self, command: str) -> None:
        self.command = command
        self.arguments: list[str] = []
        self.dialect = "sqlite"
        self.format = ""
        self.folder = "migrations"
        self.down = False
        self.dry_run = False
        self.accept = False
        self.title = ""  # of make and squash
        self.count = 1  # the N of undo and squash


def parse_command_line(words: list[str]) -> Request:
    if not words:
        raise UsageError("a command is missing")
    command = words[0]
    if command not in COMMANDS:
        raise UsageError("unknown command " + command)
    form = COMMANDS[command]
    request = Request(command)
    if form.formats:
        request.format = form.formats[0]
    position = 1
    while position < len(words):
        word = words[position]
        position += 1
        if not word.startswith("-"):
            request.arguments.append(word)
            continue
        if word not in form.options:
            raise UsageError("unknown option " + word)
        if word in FLAGS:
            set_flag(request, word)
            continue
        if position == len(words):
            raise UsageError("no value for " + word)
        set_option(request, word, words[position])
        position += 1
    if not form.arguments <= len(request.arguments) <= form.arguments + form.optional:
        raise UsageError("wrong number of arguments")
    if command == "make":
        request.title = read_title(request.arguments[1])
    elif command == "squash":
        request.count = read_count(request.arguments[0], 2)
        request.title = read_title(request.arguments[1])
    elif command == "undo" and request.arguments:
        request.count = read_count(request.arguments[0], 1)
    return request


def read_title(word: str) -> str:
    if not consists_of(word, LETTERS + DIGITS + "_"):
        raise UsageError("not a title: " + word)
    return word


def read_count(word: str, least: int) -> int:
    if not is_whole(word, least, 9999):
        raise UsageError("not a number of migrations: " + word)
    return int(word)


def set_flag(request: Request, option: str) -> None:
    if option == "--down":
        request.down = True
    elif option == "--accept":
        request.accept = True
    else:
        request.dry_run = True


def set_option(request: Request, option: str, value: str) -> None:
    if option == "--dialect":
        if value not in DIALECTS:
            raise UsageError("unknown dialect " + value)
        request.dialect = value
    elif option == "--format":
        if value not in COMMANDS[request.command].formats:
            raise UsageError("unknown format " + value)
        request.format = value
    else:
        if value == "":
            raise UsageError("empty value for " + option)
        request.folder = value
