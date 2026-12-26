"""Reads command lines, starts the commands and runs batches."""

import sys

import commands
from arguments import Arguments, split_arguments, split_line
from errors import Refused, StoreError, UsageError

DONE = 0
WRONG_USAGE = 2
WRONG_STORE = 3
REFUSED = 4

STORE_OPTION = "--store"
DEFAULT_STORE = "issues"

# The options of each command besides --store.
COMMAND_OPTIONS = {
    "init": ["--people", "--labels"],
    "new": ["--by", "--on", "--priority", "--owner", "--labels", "--due"],
    "set": ["--by", "--on"],
    "say": ["--by", "--on"],
    "show": ["--format"],
    "list": ["--sort", "--format"],
    "board": ["--by"],
    "agenda": ["--on"],
    "history": ["--person", "--from", "--to", "--last", "--format"],
    "field": [],
    "steps": [],
    "work": ["--by", "--on"],
    "hours": ["--by", "--from", "--to", "--format"],
    "archive": ["--before"],
    "restore": [],
    "batch": [],
}
# The options without a value of the commands that have any.
COMMAND_FLAGS = {
    "list": ["--all"],
    "board": ["--all"],
    "history": ["--all"],
    "hours": ["--all"],
    "archive": ["--dry-run"],
}


def _start_command(command: str, folder: str, arguments: Arguments) -> None:
    if command == "init":
        commands.run_init(folder, arguments)
    elif command == "new":
        commands.run_new(folder, arguments)
    elif command == "set":
        commands.run_set(folder, arguments)
    elif command == "say":
        commands.run_say(folder, arguments)
    elif command == "show":
        commands.run_show(folder, arguments)
    elif command == "list":
        commands.run_list(folder, arguments)
    elif command == "board":
        commands.run_board(folder, arguments)
    elif command == "work":
        commands.run_work(folder, arguments)
    elif command == "hours":
        commands.run_hours(folder, arguments)
    elif command == "steps":
        commands.run_steps(folder, arguments)
    elif command == "archive":
        commands.run_archive(folder, arguments)
    elif command == "restore":
        commands.run_restore(folder, arguments)
    elif command == "field":
        commands.run_field(folder, arguments)
    elif command == "agenda":
        commands.run_agenda(folder, arguments)
    else:
        commands.run_history(folder, arguments)


def _run_batch_line(folder: str, line: str) -> None:
    words = split_line(line)
    if not words or words[0] not in COMMAND_OPTIONS or words[0] == "batch":
        raise UsageError("unknown command")
    # Without --store among the options, using it is wrong.
    options = COMMAND_OPTIONS[words[0]]
    arguments = split_arguments(words[1:], options, COMMAND_FLAGS.get(words[0], []))
    _start_command(words[0], folder, arguments)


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
    if not words or words[0] not in COMMAND_OPTIONS:
        raise UsageError("unknown or missing command")
    command = words[0]
    options = COMMAND_OPTIONS[command] + [STORE_OPTION]
    arguments = split_arguments(words[1:], options, COMMAND_FLAGS.get(command, []))
    folder = arguments.optional(STORE_OPTION, DEFAULT_STORE)
    if command == "batch":
        if arguments.positional:
            raise UsageError("wrong number of arguments")
        return _run_batch(folder)
    _start_command(command, folder, arguments)
    return DONE


def run(words: list[str]) -> int:
    """Runs the program with these arguments and returns its exit status."""
    try:
        return _run_words(words)
    except (UsageError, StoreError, Refused) as error:
        return _report(error)
