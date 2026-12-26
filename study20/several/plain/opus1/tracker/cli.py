"""The command line, and `batch`, which reads command lines from stdin."""

import shlex
import sys

import commands
from arguments import Command, parse
from errors import TrackerError, UsageError
from store import Store

AUTHOR = ("--by", "--on")

# What can stand in a line of a batch. The store is not an option there.
COMMANDS = {
    "init": Command(commands.init, 1, 1, ("--people",), ("--labels",)),
    "new": Command(commands.new, 1, 1, AUTHOR, ("--priority", "--owner", "--labels")),
    "set": Command(commands.set_fields, 2, None, AUTHOR),
    "say": Command(commands.say, 2, 2, AUTHOR),
    "show": Command(commands.show, 1, 1, options=("--format",)),
    "list": Command(commands.list_issues, 0, 1, options=("--sort", "--format")),
    "board": Command(commands.board, 0, 1, options=("--by",)),
}


def _run_command(argv, store):
    """Runs a command other than batch and prints its lines."""
    invocation = parse(argv, COMMANDS)
    try:
        run = invocation.command.make_run(invocation)
    except ValueError as error:
        raise UsageError(str(error)) from None
    for line in run(store):
        print(line)


def _report(error):
    """Prints what belongs to a failure and returns its status."""
    if error.output is None:
        print(f"tracker: {error}", file=sys.stderr)
    else:
        print(error.output)
    return error.status


def _run_batch(store):
    text = sys.stdin.buffer.read().decode("utf-8", "surrogateescape")
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            _run_command(_split_line(line), store)
        except TrackerError as error:
            status = _report(error)
            print(f"stopped at line {number}")
            return status
    return 0


def _split_line(line):
    try:
        return shlex.split(line)
    except ValueError as error:
        raise UsageError(str(error)) from None


def _split_store(argv):
    """Takes `--store DIR` out of argv; returns the rest and the Store."""
    if "--store" not in argv[1:]:
        return argv, Store("issues")
    position = argv.index("--store", 1)
    if position + 1 == len(argv):
        raise UsageError("--store needs a value")
    return argv[:position] + argv[position + 2:], Store(argv[position + 1])


def main(argv):
    """Runs one command line and returns the exit status."""
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    try:
        argv, store = _split_store(argv)
        if argv[:1] == ["batch"]:
            if len(argv) > 1:
                raise UsageError("batch takes nothing but --store")
            return _run_batch(store)
        _run_command(argv, store)
    except TrackerError as error:
        return _report(error)
    return 0
