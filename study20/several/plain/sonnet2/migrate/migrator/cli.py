"""Command line handling."""
import re
import sys

from . import commands
from .errors import Failure
from .sql import DIALECTS


class UsageError(Exception):
    pass


# Options: name -> allowed values (None: any value; FLAG: takes no value).
FLAG = object()
_DIALECT = {"--dialect": tuple(DIALECTS)}
_DIR = {"--dir": None}

# command: (function, number of arguments, options)
COMMANDS = {
    "check": (commands.check, 1, {}),
    "format": (commands.format_schema, 1, {}),
    "sql": (commands.sql, 1, _DIALECT),
    "diff": (commands.diff, 2,
             {"--format": ("text", "sql", "json"), "--down": FLAG, **_DIALECT}),
    "make": (commands.make, 2, {**_DIR, "--dry-run": FLAG, **_DIALECT}),
    "log": (commands.log, 0, _DIR),
}


def parse_command(argv):
    """(function, arguments, options) of a command line."""
    if not argv or argv[0] not in COMMANDS:
        raise UsageError("unknown or missing command")
    function, count, allowed = COMMANDS[argv[0]]
    arguments, options = [], {}
    words = iter(argv[1:])
    for word in words:
        if not word.startswith("-"):
            arguments.append(word)
        elif word not in allowed:
            raise UsageError(f"unknown option {word}")
        elif allowed[word] is FLAG:
            options[word] = True
        else:
            value = next(words, None)
            if value is None or value.startswith("-"):
                raise UsageError(f"{word} needs a value")
            if allowed[word] is not None and value not in allowed[word]:
                raise UsageError(f"wrong value for {word}")
            options[word] = value
    if len(arguments) != count:
        raise UsageError("wrong number of arguments")
    if argv[0] == "make" and not re.fullmatch(r"[a-z0-9_]+", arguments[1]):
        raise UsageError("wrong title")
    return function, arguments, options


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    try:
        function, arguments, options = parse_command(argv)
    except UsageError as failure:
        print(f"usage error: {failure}", file=sys.stderr)
        return 2
    try:
        sys.stdout.write(function(arguments, options))
    except Failure as failure:
        for line in failure.lines:
            print(line)
        return failure.status
    return 0
