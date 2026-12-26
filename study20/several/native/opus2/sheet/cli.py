"""Reads the command line and starts the command."""

import sys

import commands
from arguments import Arguments, split_arguments
from errors import FileError, UsageError
from places import Area, Cell, area_between, is_cell_name, parse_cell

WRONG_USAGE = 2
WRONG_FILE = 3

FORMATS = ["grid", "csv", "json"]
COMMANDS = ["calc", "get", "set", "copy", "check"]


def _cell_argument(text: str) -> Cell:
    if not is_cell_name(text):
        raise UsageError(f"{text} is not a cell")
    return parse_cell(text)


def _area_argument(text: str) -> Area:
    corners = text.split(":")
    if len(corners) > 2:
        raise UsageError(f"{text} is not an area")
    return area_between(_cell_argument(corners[0]), _cell_argument(corners[-1]))


def _change_argument(text: str) -> tuple[Cell, str]:
    name, sign, content = text.partition("=")
    if not sign:
        raise UsageError(f"{text} has no =")
    return (_cell_argument(name), content)


def _expect_count(words: list[str], count: int) -> None:
    if len(words) != count:
        raise UsageError(f"{count} arguments expected")


def _expect_some_after_file(words: list[str]) -> None:
    if len(words) < 2:
        raise UsageError("too few arguments")


def _run_calc(arguments: Arguments) -> int:
    _expect_count(arguments.positional, 1)
    options = arguments.options
    form = options.get("--format", "grid")
    if form not in FORMATS:
        raise UsageError(f"unknown format {form}")
    area: Area | None = None
    if "--range" in options:
        area = _area_argument(options["--range"])
    formulas = "--formulas" in arguments.flags
    out = options.get("--out", "")
    return commands.calc(arguments.positional[0], area, form, formulas, out)


def _run_command(command: str, words: list[str]) -> int:
    if command == "calc":
        return _run_calc(split_arguments(words, ["--range", "--format", "--out"], ["--formulas"]))
    positional = split_arguments(words, [], []).positional
    if command == "get":
        _expect_some_after_file(positional)
        return commands.get(positional[0], [_cell_argument(word) for word in positional[1:]])
    if command == "set":
        _expect_some_after_file(positional)
        changes = [_change_argument(word) for word in positional[1:]]
        return commands.set_contents(positional[0], changes)
    if command == "copy":
        _expect_count(positional, 3)
        area = _area_argument(positional[1])
        return commands.copy_area(positional[0], area, _cell_argument(positional[2]))
    _expect_count(positional, 1)
    return commands.check(positional[0])


def run(words: list[str]) -> int:
    """Runs the program with these arguments and returns its exit status."""
    try:
        if not words or words[0] not in COMMANDS:
            raise UsageError("unknown or missing command")
        return _run_command(words[0], words[1:])
    except UsageError as error:
        print(f"wrong usage: {error}", file=sys.stderr)
        return WRONG_USAGE
    except FileError as error:
        print(f"error {error.path}:{error.line}")
        return WRONG_FILE
