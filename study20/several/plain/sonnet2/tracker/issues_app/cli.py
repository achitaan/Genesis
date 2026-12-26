"""Splitting the command line, running commands and batch."""
import shlex
import sys

from .commands import COMMANDS
from .errors import CommandError, UsageError
from .store import Store

_DEFAULT_STORE = "issues"


def split_options(words, allowed):
    """Separate the arguments from the options, which all take a value."""
    arguments, options = [], {}
    words = iter(words)
    for word in words:
        if not word.startswith("-"):
            arguments.append(word)
            continue
        if word not in allowed:
            raise UsageError(f"unknown option {word}")
        value = next(words, None)
        if value is None or value.startswith("-"):
            raise UsageError(f"{word} needs a value")
        options[word] = value
    return arguments, options


def execute(argv, store_directory=None):
    """Run one command; store_directory is given for the lines of a batch."""
    if not argv:
        raise UsageError("no command")
    name, words = argv[0], argv[1:]
    in_batch = store_directory is not None
    if name == "batch" and not in_batch:
        arguments, options = split_options(words, ("--store",))
        if arguments:
            raise UsageError("batch takes no arguments")
        return run_batch(options.get("--store", _DEFAULT_STORE))
    if name not in COMMANDS:
        raise UsageError(f"unknown command {name}")
    build, least, most, required, optional = COMMANDS[name]
    allowed = required + optional + (() if in_batch else ("--store",))
    arguments, options = split_options(words, allowed)
    if len(arguments) < least or (most is not None and len(arguments) > most):
        raise UsageError("wrong number of arguments")
    missing = [option for option in required if option not in options]
    if missing:
        raise UsageError(f"missing {missing[0]}")
    run = build(arguments, options)
    run(Store(options.get("--store", store_directory or _DEFAULT_STORE)))
    return 0


def report(failure):
    """Print what a failed command says and return its status."""
    if failure.output() is None:
        print(f"usage error: {failure}", file=sys.stderr)
    else:
        print(failure.output())
    return failure.status


def run_batch(store_directory):
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            try:
                words = shlex.split(line)
            except ValueError as failure:
                raise UsageError(str(failure)) from None
            execute(words, store_directory)
        except CommandError as failure:
            status = report(failure)
            print(f"stopped at line {number}")
            return status
    return 0


def main(argv):
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8", errors="surrogateescape")
    try:
        return execute(argv)
    except CommandError as failure:
        return report(failure)
