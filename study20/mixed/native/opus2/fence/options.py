"""Reads the command line."""

ALLOWED = {"check": ["-p"], "show": ["-p", "-f", "-o"], "test": ["-p", "-f", "-o"],
           "audit": ["-p", "-f", "-o"]}
FORMATS = ["text", "csv", "json"]


class UsageError(Exception):
    """Wrong command line."""


class Options:
    def __init__(self) -> None:
        self.command = ""
        self.policy = "main"
        self.form = "text"
        self.has_out = False
        self.out = ""
        self.files: list[str] = []


def parse_options(args: list[str]) -> Options:
    options = Options()
    if len(args) == 0 or args[0] not in ALLOWED:
        raise UsageError("the first argument must be check, show, test or audit")
    options.command = args[0]
    position = 1
    while position < len(args) and args[position].startswith("-"):
        option = args[position]
        if option not in ALLOWED[options.command]:
            raise UsageError("unknown option " + option)
        if position + 1 == len(args):
            raise UsageError("missing value of " + option)
        value = args[position + 1]
        position += 2
        if option == "-p":
            options.policy = value
        elif option == "-f":
            if value not in FORMATS:
                raise UsageError("unknown format " + value)
            options.form = value
        else:
            options.has_out = True
            options.out = value
    options.files = args[position:]
    expected = 2 if options.command == "test" else 1
    if len(options.files) != expected:
        raise UsageError("wrong number of files")
    return options
