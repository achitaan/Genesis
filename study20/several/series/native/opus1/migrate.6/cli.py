"""Reads the command line and starts the command."""

import sys

import commands
from arguments import Arguments, split_arguments
from errors import NotAccepted, SchemaError, UsageError
from sql.dialects import DIALECTS, SQLITE

DONE = 0
WRONG_USAGE = 2
WRONG_SCHEMA = 3
NOT_ACCEPTED = 4

DIFF_FORMATS = ["text", "sql", "json"]
RISKS_FORMATS = ["text", "json"]
DOCS_FORMATS = ["markdown", "json"]
TITLE_CHARACTERS = "abcdefghijklmnopqrstuvwxyz0123456789_"
DEFAULT_FOLDER = "migrations"

# For each command the number of arguments, the options with a value and the flags.
ARGUMENT_COUNTS = {"check": 1, "format": 1, "files": 1, "docs": 1, "sql": 1, "diff": 2, "risks": 2, "make": 2, "log": 0}
OPTIONS = {
    "check": [],
    "format": [],
    "files": [],
    "docs": ["--format"],
    "sql": ["--dialect"],
    "diff": ["--format", "--dialect"],
    "risks": ["--format"],
    "make": ["--dir", "--dialect"],
    "log": ["--dir"],
}
FLAGS = {
    "check": [],
    "format": [],
    "files": [],
    "docs": [],
    "sql": [],
    "diff": ["--down"],
    "risks": ["--down"],
    "make": ["--dry-run", "--accept"],
    "log": [],
}


def _choice(arguments: Arguments, option: str, default: str, choices: list[str]) -> str:
    value = arguments.options.get(option, default)
    if value not in choices:
        raise UsageError(f"{value!r} does not go with {option}")
    return value


def _title(text: str) -> str:
    if not text or not all(char in TITLE_CHARACTERS for char in text):
        raise UsageError(f"{text!r} is not a title")
    return text


def _run_command(words: list[str]) -> None:
    if not words or words[0] not in ARGUMENT_COUNTS:
        raise UsageError("unknown or missing command")
    command = words[0]
    arguments = split_arguments(words[1:], OPTIONS[command], FLAGS[command])
    given = arguments.positional
    if len(given) != ARGUMENT_COUNTS[command]:
        raise UsageError("wrong number of arguments")
    dialect = _choice(arguments, "--dialect", SQLITE, DIALECTS)
    folder = arguments.options.get("--dir", DEFAULT_FOLDER)
    if command == "check":
        commands.check(given[0])
    elif command == "format":
        commands.format_file(given[0])
    elif command == "files":
        commands.files(given[0])
    elif command == "docs":
        commands.docs(given[0], _choice(arguments, "--format", "markdown", DOCS_FORMATS))
    elif command == "sql":
        commands.sql(given[0], dialect)
    elif command == "diff":
        form = _choice(arguments, "--format", "text", DIFF_FORMATS)
        commands.diff(given[0], given[1], form, "--down" in arguments.flags, dialect)
    elif command == "risks":
        form = _choice(arguments, "--format", "text", RISKS_FORMATS)
        commands.risks(given[0], given[1], form, "--down" in arguments.flags)
    elif command == "make":
        dry_run = "--dry-run" in arguments.flags
        is_accepted = "--accept" in arguments.flags
        commands.make(given[0], _title(given[1]), folder, dry_run, is_accepted, dialect)
    else:
        commands.log(folder)


def run(words: list[str]) -> int:
    """Runs the program with these arguments and returns its exit status."""
    try:
        _run_command(words)
    except UsageError as error:
        print(f"wrong usage: {error}", file=sys.stderr)
        return WRONG_USAGE
    except SchemaError as error:
        for line in error.lines:
            print(line)
        return WRONG_SCHEMA
    except NotAccepted as error:
        print(error)
        return NOT_ACCEPTED
    return DONE
