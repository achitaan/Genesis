"""The command line."""
from errors import UsageError
from report import FORMATS, TEXT

CHECK = "check"
SHOW = "show"
TEST = "test"
AUDIT = "audit"


class Options:
    def __init__(self, command: str) -> None:
        self.command = command
        self.policy = "main"
        self.style = TEXT
        self.has_out = False
        self.out = ""
        self.files: list[str] = []


def parse_options(args: list[str]) -> Options:
    if len(args) == 0 or args[0] not in [CHECK, SHOW, TEST, AUDIT]:
        raise UsageError("the command is check, show, test or audit")
    options = Options(args[0])
    at = 1
    while at < len(args) and args[at].startswith("-"):
        name = args[at]
        if at + 1 >= len(args):
            raise UsageError("missing value of " + name)
        value = args[at + 1]
        at += 2
        if name == "-p":
            options.policy = value
        elif name == "-f" and options.command != CHECK:
            if value not in FORMATS:
                raise UsageError("unknown format " + value)
            options.style = value
        elif name == "-o" and options.command != CHECK:
            options.has_out = True
            options.out = value
        else:
            raise UsageError("unknown option " + name)
    options.files = args[at:]
    if len(options.files) != (2 if options.command == TEST else 1):
        raise UsageError("wrong number of files")
    for path in options.files:
        if path == "" or path.startswith("-"):
            raise UsageError("not a file name: " + path)
    return options
