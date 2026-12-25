"""The command line."""

import sys

import commands
from arguments import Command, parse
from errors import SheetError, UsageError

COMMANDS = {
    "calc": Command(
        commands.calc, 1, 1, ("--range", "--format", "--out"), ("--formulas",)
    ),
    "get": Command(commands.get, 2, None),
    "set": Command(commands.set_cells, 2, None),
    "copy": Command(commands.copy, 3, 3),
    "check": Command(commands.check, 1, 1),
}


def _run(argv):
    invocation = parse(argv, COMMANDS)
    try:
        return invocation.command.run(invocation)
    except ValueError as error:
        raise UsageError(str(error)) from None


def main(argv):
    """Runs one command line and returns the exit status."""
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    sys.setrecursionlimit(50_000)  # for deeply nested formulas
    sys.set_int_max_str_digits(0)  # numbers are exact, however long
    try:
        lines, status = _run(argv)
    except SheetError as error:
        if error.output is None:
            print(f"sheet: {error}", file=sys.stderr)
        else:
            print(error.output)
        return error.status
    for line in lines:
        print(line)
    return status
