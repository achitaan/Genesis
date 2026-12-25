"""Reads the command line and starts the command."""

import sys

import commands
import migrations
from arguments import Arguments, split_arguments
from errors import Refused, SchemaError, UsageError
from schema.words import is_whole_between
from sql.dialects import DIALECTS, SQLITE

DONE = 0
WRONG_USAGE = 2
WRONG_SCHEMA = 3
REFUSED = 4

FORMATS = ["text", "sql", "json"]
DOCS_FORMATS = ["markdown", "json"]
RISKS_FORMATS = ["text", "json"]
TITLE_CHARACTERS = "abcdefghijklmnopqrstuvwxyz0123456789_"
DEFAULT_FOLDER = "migrations"
MOST_MIGRATIONS = 9999

# For each command the least and the most arguments, the options with a value and the flags.
ARGUMENT_COUNTS = {
    "check": (1, 1),
    "files": (1, 1),
    "format": (1, 1),
    "sql": (1, 1),
    "docs": (1, 1),
    "diff": (2, 2),
    "risks": (2, 2),
    "make": (2, 2),
    "log": (0, 0),
    "undo": (0, 1),
    "squash": (2, 2),
}
OPTIONS = {
    "check": [],
    "files": [],
    "format": [],
    "sql": ["--dialect"],
    "docs": ["--format"],
    "diff": ["--format", "--dialect"],
    "risks": ["--format"],
    "make": ["--dir", "--dialect"],
    "log": ["--dir"],
    "undo": ["--dir"],
    "squash": ["--dir", "--dialect"],
}
FLAGS = {
    "check": [],
    "files": [],
    "format": [],
    "sql": [],
    "docs": [],
    "diff": ["--down"],
    "risks": ["--down"],
    "make": ["--dry-run", "--accept"],
    "log": [],
    "undo": [],
    "squash": [],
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


def _number(text: str, least: int) -> int:
    if not is_whole_between(text, least, MOST_MIGRATIONS):
        raise UsageError(f"{text!r} is not a number from {least} to {MOST_MIGRATIONS}")
    return int(text)


def _run_command(words: list[str]) -> None:
    if not words or words[0] not in ARGUMENT_COUNTS:
        raise UsageError("unknown or missing command")
    command = words[0]
    arguments = split_arguments(words[1:], OPTIONS[command], FLAGS[command])
    given = arguments.positional
    least, most = ARGUMENT_COUNTS[command]
    if not least <= len(given) <= most:
        raise UsageError("wrong number of arguments")
    dialect = _choice(arguments, "--dialect", SQLITE, DIALECTS)
    folder = arguments.options.get("--dir", DEFAULT_FOLDER)
    if command == "check":
        commands.check(given[0])
    elif command == "files":
        commands.files(given[0])
    elif command == "format":
        commands.format_file(given[0])
    elif command == "sql":
        commands.sql(given[0], dialect)
    elif command == "docs":
        commands.docs(given[0], _choice(arguments, "--format", "markdown", DOCS_FORMATS))
    elif command == "diff":
        form = _choice(arguments, "--format", "text", FORMATS)
        commands.diff(given[0], given[1], form, "--down" in arguments.flags, dialect)
    elif command == "risks":
        form = _choice(arguments, "--format", "text", RISKS_FORMATS)
        commands.risks(given[0], given[1], form, "--down" in arguments.flags)
    elif command == "make":
        dry_run = "--dry-run" in arguments.flags
        accept = "--accept" in arguments.flags
        migrations.make(given[0], _title(given[1]), folder, dry_run, accept, dialect)
    elif command == "undo":
        migrations.undo(_number(given[0], 1) if given else 1, folder)
    elif command == "squash":
        migrations.squash(_number(given[0], 2), _title(given[1]), folder, dialect)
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
    except Refused as error:
        print(error)
        return REFUSED
    return DONE
