"""Reads the command line and starts the command."""

import sys

import commands
import migrations
from arguments import Arguments, split_arguments
from errors import NotPossible, SchemaError, UsageError
from schema.words import is_whole
from sql.dialects import DIALECTS, SQLITE

DONE = 0
WRONG_USAGE = 2
WRONG_SCHEMA = 3
NOT_POSSIBLE = 4

DIFF_FORMATS = ["text", "sql", "json"]
RISKS_FORMATS = ["text", "json"]
DOCS_FORMATS = ["markdown", "json"]
TITLE_CHARACTERS = "abcdefghijklmnopqrstuvwxyz0123456789_"
DEFAULT_FOLDER = "migrations"
MOST_MIGRATIONS = 9999  # that undo and squash take at once

# For each command the least and the most arguments, the options with a value and the flags.
ARGUMENT_COUNTS = {
    "check": (1, 1),
    "format": (1, 1),
    "files": (1, 1),
    "docs": (1, 1),
    "sql": (1, 1),
    "diff": (2, 2),
    "risks": (2, 2),
    "make": (2, 2),
    "undo": (0, 1),
    "squash": (2, 2),
    "log": (0, 0),
}
OPTIONS = {
    "check": [],
    "format": [],
    "files": [],
    "docs": ["--format"],
    "sql": ["--dialect"],
    "diff": ["--format", "--dialect"],
    "risks": ["--format"],
    "make": ["--dir", "--dialect"],
    "undo": ["--dir"],
    "squash": ["--dir", "--dialect"],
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
    "undo": [],
    "squash": [],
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


def _count(text: str, least: int) -> int:
    if not is_whole(text, least, MOST_MIGRATIONS):
        raise UsageError(f"{text!r} is not a number of migrations")
    return int(text)


def _run_command(words: list[str]) -> None:
    if not words or words[0] not in ARGUMENT_COUNTS:
        raise UsageError("unknown or missing command")
    command = words[0]
    arguments = split_arguments(words[1:], OPTIONS[command], FLAGS[command])
    given = arguments.positional
    least, most = ARGUMENT_COUNTS[command]
    if len(given) < least or len(given) > most:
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
        migrations.make(given[0], _title(given[1]), folder, dry_run, is_accepted, dialect)
    elif command == "undo":
        migrations.undo(_count(given[0] if given else "1", 1), folder)
    elif command == "squash":
        migrations.squash(_count(given[0], 2), _title(given[1]), folder, dialect)
    else:
        migrations.log(folder)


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
    except NotPossible as error:
        print(error)
        return NOT_POSSIBLE
    return DONE
