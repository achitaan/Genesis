"""The command line."""
import re
import sys
from dataclasses import dataclass, field

from .commands import COMMANDS
from .dialects import DIALECTS
from .errors import ImpossibleChange, SchemaError, UsageError

FORMATS = ("text", "sql", "json")
FLAGS = {"down", "dry-run"}

# command: (options, number of arguments)
SPECS = {
    "check": ((), 1),
    "format": ((), 1),
    "sql": (("dialect",), 1),
    "diff": (("format", "down", "dialect"), 2),
    "make": (("dir", "dry-run", "dialect"), 2),
    "log": (("dir",), 0),
}


@dataclass
class Request:
    command: str
    arguments: list
    options: dict = field(default_factory=dict)

    @property
    def dialect(self):
        return self.options.get("dialect", "sqlite")

    @property
    def format(self):
        return self.options.get("format", "text")

    @property
    def folder(self):
        return self.options.get("dir", "migrations")


def parse(argv):
    if not argv or argv[0] not in SPECS:
        raise UsageError("expected one of: " + ", ".join(SPECS))
    command = argv[0]
    allowed, count = SPECS[command]
    request = Request(command, [])
    words = iter(argv[1:])
    for word in words:
        if not word.startswith("--"):
            request.arguments.append(word)
            continue
        name = word[2:]
        if name not in allowed or name in request.options:
            raise UsageError("unexpected option " + word)
        if name in FLAGS:
            request.options[name] = True
            continue
        value = next(words, None)
        if not value or value.startswith("-"):
            raise UsageError("missing value for " + word)
        request.options[name] = value
    if len(request.arguments) != count:
        raise UsageError("wrong number of arguments for " + command)
    if request.dialect not in DIALECTS:
        raise UsageError("unknown dialect")
    if request.format not in FORMATS:
        raise UsageError("unknown format")
    if request.folder.endswith("/"):
        raise UsageError("DIR must not end with /")
    if command == "make" and not re.fullmatch(r"[a-z0-9_]+",
                                              request.arguments[1]):
        raise UsageError("not a title")
    return request


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape",
                           newline="\n")
    try:
        request = parse(argv)
        output = COMMANDS[request.command](request)
    except UsageError as error:
        print("migrate: %s" % error, file=sys.stderr)
        return error.status
    except (SchemaError, ImpossibleChange) as error:
        print(error)
        return error.status
    except OSError as error:
        print("migrate: %s" % error, file=sys.stderr)
        return 1
    sys.stdout.write(output)
    return 0
