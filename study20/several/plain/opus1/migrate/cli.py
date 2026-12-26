"""The command line: checks its values and runs the command."""

import re
import sys

import commands
from arguments import Command, parse
from errors import MigrateError, UsageError
from sql import DIALECTS

COMMANDS = {
    "check": Command(commands.check, 1, 1),
    "format": Command(commands.format_schema, 1, 1),
    "sql": Command(commands.sql, 1, 1, ("--dialect",)),
    "diff": Command(commands.diff, 2, 2, ("--format", "--dialect"), ("--down",)),
    "make": Command(commands.make, 2, 2, ("--dir", "--dialect"), ("--dry-run",)),
    "log": Command(commands.log, options=("--dir",)),
}

FORMATS = ("text", "sql", "json")
TITLE = re.compile(r"[a-z0-9_]+")


def _make_request(invocation):
    request = commands.Request(invocation.arguments)
    for option, value in invocation.options.items():
        setattr(request, option.removeprefix("--").replace("-", "_"), value)
    if request.format not in FORMATS:
        raise UsageError(f"unknown format {request.format}")
    if request.dialect not in DIALECTS:
        raise UsageError(f"unknown dialect {request.dialect}")
    if invocation.command.run is commands.make and not TITLE.fullmatch(request.arguments[1]):
        raise UsageError(f"not a title: {request.arguments[1]}")
    return request


def main(argv):
    """Runs one command line and returns the exit status."""
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    status = 0
    try:
        invocation = parse(argv, COMMANDS)
        lines = invocation.command.run(_make_request(invocation))
    except MigrateError as error:
        lines, status = error.output, error.status
        if not lines:
            print(f"migrate: {error}", file=sys.stderr)
    for line in lines:
        print(line)
    return status
