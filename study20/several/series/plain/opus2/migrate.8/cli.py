"""Reads and checks the command line."""

LETTERS = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"


COMMANDS = [
    "check", "format", "files", "docs", "sql", "diff", "risks", "make", "undo", "squash", "log",
]
# The formats of the commands that have several; the first is the default.
FORMATS = {
    "docs": ["markdown", "json"],
    "diff": ["text", "sql", "json"],
    "risks": ["text", "json"],
}


class UsageError(Exception):
    """The command line is wrong."""


class Request:
    def __init__(self, command: str):
        self.command = command
        self.arguments: list[str] = []
        self.count = 1  # how many migrations undo and squash are about
        self.dialect = "sqlite"
        self.format = FORMATS[command][0] if command in FORMATS else ""
        self.folder = "migrations"
        self.down = False
        self.dry_run = False
        self.accept = False


def allowed_options(command: str) -> list[str]:
    if command == "sql":
        return ["--dialect"]
    if command == "docs":
        return ["--format"]
    if command == "diff":
        return ["--format", "--down", "--dialect"]
    if command == "risks":
        return ["--format", "--down"]
    if command == "make":
        return ["--dir", "--dry-run", "--dialect", "--accept"]
    if command == "squash":
        return ["--dir", "--dialect"]
    if command == "undo" or command == "log":
        return ["--dir"]
    return []


def argument_counts(command: str) -> list[int]:
    if command in ["diff", "risks", "make", "squash"]:
        return [2]
    if command == "undo":
        return [0, 1]
    if command == "log":
        return [0]
    return [1]


def set_option(request: Request, option: str, value: str) -> None:
    if option == "--dialect":
        if value not in ["sqlite", "postgres", "mysql"]:
            raise UsageError("unknown dialect")
        request.dialect = value
    elif option == "--format":
        if value not in FORMATS[request.command]:
            raise UsageError("unknown format")
        request.format = value
    else:
        request.folder = value


def is_title(text: str) -> bool:
    if text == "":
        return False
    for char in text:
        if char not in LETTERS and char not in DIGITS and char != "_":
            return False
    return True


def parse_count(text: str, least: int) -> int:
    """A number of migrations, up to 9999 and without leading zeros."""
    for char in text:
        if char not in DIGITS:
            raise UsageError("bad number")
    if text == "" or text[0] == "0" or len(text) > 4 or int(text) < least:
        raise UsageError("bad number")
    return int(text)


def check_arguments(request: Request) -> None:
    arguments = request.arguments
    if len(arguments) not in argument_counts(request.command):
        raise UsageError("wrong number of arguments")
    if request.command in ["make", "squash"] and not is_title(arguments[1]):
        raise UsageError("bad title")
    if request.command == "squash":
        request.count = parse_count(arguments[0], 2)
    if request.command == "undo" and len(arguments) > 0:
        request.count = parse_count(arguments[0], 1)


def parse_command_line(words: list[str]) -> Request:
    if len(words) == 0 or words[0] not in COMMANDS:
        raise UsageError("unknown or missing command")
    request = Request(words[0])
    allowed = allowed_options(request.command)
    index = 1
    while index < len(words):
        word = words[index]
        if not word.startswith("-"):
            request.arguments.append(word)
        elif word not in allowed:
            raise UsageError("unknown option " + word)
        elif word == "--down":
            request.down = True
        elif word == "--dry-run":
            request.dry_run = True
        elif word == "--accept":
            request.accept = True
        else:
            if index + 1 >= len(words):
                raise UsageError("missing value of " + word)
            index += 1
            set_option(request, word, words[index])
        index += 1
    check_arguments(request)
    return request
