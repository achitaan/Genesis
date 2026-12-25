"""The command line."""
from dataclasses import dataclass, field


class UsageError(Exception):
    """Wrong usage: exit status 2."""


@dataclass
class Options:
    command: str
    policy: str = "main"
    format: str = "text"
    out: str | None = None
    files: list = field(default_factory=list)


OPTION_NAMES = {"-p": "policy", "-f": "format", "-o": "out"}
FORMATS = ("text", "csv", "json")

# command: (its options, the number of its files)
COMMANDS = {
    "check": (("-p",), 1),
    "show": (("-p", "-f", "-o"), 1),
    "test": (("-p", "-f", "-o"), 2),
    "audit": (("-p", "-f", "-o"), 1),
}


def parse_arguments(args):
    if not args or args[0] not in COMMANDS:
        raise UsageError("expected a command: " + ", ".join(COMMANDS))
    allowed, file_count = COMMANDS[args[0]]
    options = Options(args[0])
    position = 1
    while position < len(args) and args[position].startswith("-"):
        option = args[position]
        if option not in allowed:
            raise UsageError(f"unknown option {option}")
        if position + 1 == len(args):
            raise UsageError(f"{option} needs a value")
        value = args[position + 1]
        if option == "-f" and value not in FORMATS:
            raise UsageError(f"unknown format {value}")
        setattr(options, OPTION_NAMES[option], value)
        position += 2
    options.files = args[position:]
    if len(options.files) != file_count:
        raise UsageError("wrong number of files")
    return options
