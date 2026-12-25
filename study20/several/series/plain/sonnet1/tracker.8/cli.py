"""Reads command lines, starts the commands and runs batches."""

import sys
from dataclasses import dataclass, field
from typing import Callable

from arguments import Arguments, split_arguments, split_line
from commands.archiving import run_archive, run_restore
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


@dataclass
class Command:
    start: Callable[[str, Arguments], None]
    options: list[str] = field(default_factory=list)  # besides --store
    flags: list[str] = field(default_factory=list)  # options without a value


# All commands but batch.
COMMANDS = {
    "init": Command(run_init, ["--people", "--labels"]),
    "new": Command(run_new, ["--by", "--on", "--priority", "--owner", "--labels", "--due"]),
    "set": Command(run_set, ["--by", "--on"]),
    "say": Command(run_say, ["--by", "--on"]),
    "work": Command(run_work, ["--by", "--on"]),
    "field": Command(run_field),
    "steps": Command(run_steps),
    "archive": Command(run_archive, ["--before"], ["--dry-run"]),
    "restore": Command(run_restore),
    "show": Command(run_show, ["--format"]),
    "list": Command(run_list, ["--sort", "--format"], ["--all"]),
    "board": Command(run_board, ["--by"], ["--all"]),
    "agenda": Command(run_agenda, ["--on"]),
    "history": Command(run_history, ["--person", "--from", "--to", "--last", "--format"], ["--all"]),
    "hours": Command(run_hours, ["--by", "--from", "--to", "--format"], ["--all"]),
}


def _run_batch_line(folder: str, line: str) -> None:
    words = split_line(line)
    if not words or words[0] not in COMMANDS:
        raise UsageError("unknown command")
    # Without --store among the options, using it is wrong.
    command = COMMANDS[words[0]]
    command.start(folder, split_arguments(words[1:], command.options, command.flags))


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
    name = words[0] if words else ""
    if name != BATCH and name not in COMMANDS:
        raise UsageError("unknown or missing command")
    command = COMMANDS.get(name)
    options = command.options if command else []
    flags = command.flags if command else []
    arguments = split_arguments(words[1:], options + [STORE_OPTION], flags)
    folder = arguments.optional(STORE_OPTION, DEFAULT_STORE)
    if command is None:
        expect_count(arguments, 0, 0)
        return _run_batch(folder)
    command.start(folder, arguments)
    return DONE


def run(words: list[str]) -> int:
    """Runs the program with these arguments and returns its exit status."""
    try:
        return _run_words(words)
    except (UsageError, StoreError, Refused) as error:
        return _report(error)
