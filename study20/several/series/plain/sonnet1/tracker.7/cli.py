"""Reads command lines, starts the commands and runs batches."""

import sys

from arguments import split_arguments, split_line
from commands.changing import run_field, run_init, run_new, run_say, run_set, run_steps, run_work
from commands.common import expect_count
from commands.reporting import run_history, run_hours
from commands.viewing import run_agenda, run_board, run_list, run_show
from errors import Refused, StoreError, UsageError

DONE = 0
WRONG_USAGE = 2
WRONG_STORE = 3
REFUSED = 4

STORE_OPTION = "--store"
DEFAULT_STORE = "issues"

BATCH = "batch"

# Each command but batch: its options besides --store, and what runs it.
COMMANDS = {
    "init": (["--people", "--labels"], run_init),
    "new": (["--by", "--on", "--priority", "--owner", "--labels", "--due"], run_new),
    "set": (["--by", "--on"], run_set),
    "say": (["--by", "--on"], run_say),
    "field": ([], run_field),
    "steps": ([], run_steps),
    "work": (["--by", "--on"], run_work),
    "show": (["--format"], run_show),
    "list": (["--sort", "--format"], run_list),
    "board": (["--by"], run_board),
    "agenda": (["--on"], run_agenda),
    "history": (["--person", "--from", "--to", "--last", "--format"], run_history),
    "hours": (["--by", "--from", "--to", "--format"], run_hours),
}


def _run_batch_line(folder: str, line: str) -> None:
    words = split_line(line)
    if not words or words[0] not in COMMANDS:
        raise UsageError("unknown command")
    # Without --store among the options, using it is wrong.
    options, start = COMMANDS[words[0]]
    start(folder, split_arguments(words[1:], options))


def _report(error: Exception) -> int:
    """Prints what a failed command has to print and returns its status."""
    if isinstance(error, UsageError):
        print(f"wrong usage: {error}", file=sys.stderr)
        return WRONG_USAGE
    if isinstance(error, StoreError):
        print(error)
        return WRONG_STORE
    print(f"refused: {error}")
    return REFUSED


def _run_batch(folder: str) -> int:
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        try:
            _run_batch_line(folder, text)
        except (UsageError, StoreError, Refused) as error:
            status = _report(error)
            print(f"stopped at line {number}")
            return status
    return DONE


def _run_words(words: list[str]) -> int:
    command = words[0] if words else ""
    if command != BATCH and command not in COMMANDS:
        raise UsageError("unknown or missing command")
    options, start = COMMANDS.get(command, ([], None))
    arguments = split_arguments(words[1:], options + [STORE_OPTION])
    folder = arguments.optional(STORE_OPTION, DEFAULT_STORE)
    if start is None:
        expect_count(arguments, 0, 0)
        return _run_batch(folder)
    start(folder, arguments)
    return DONE


def run(words: list[str]) -> int:
    """Runs the program with these arguments and returns its exit status."""
    try:
        return _run_words(words)
    except (UsageError, StoreError, Refused) as error:
        return _report(error)
