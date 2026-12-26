"""The command line: every command becomes a request that has been checked."""

from dataclasses import dataclass

from arguments import split_words
from errors import UsageError
from textio import WHITE_SPACE
from workbook.address import Area, Cell

FORMATS = ("grid", "csv", "json")


@dataclass
class CalcRequest:
    path: str
    area: Area | None
    format: str
    formulas: bool
    out: str | None


@dataclass
class GetRequest:
    path: str
    cells: list


@dataclass
class SetRequest:
    path: str
    changes: list  # of (Cell, content); an empty content removes the cell


@dataclass
class CopyRequest:
    path: str
    area: Area
    target: Cell


@dataclass
class CheckRequest:
    path: str


def parse_command_line(words):
    if not words:
        raise UsageError("a command is missing")
    command, *rest = words
    if command not in _PARSERS:
        raise UsageError(f"unknown command {command}")
    return _PARSERS[command](rest)


def _parse_calc(words):
    arguments, options = split_words(words, ("--range", "--format", "--out"), ("--formulas",))
    _expect(len(arguments) == 1, "calc FILE")
    format_name = options.get("--format", "grid")
    _expect(format_name in FORMATS, "--format grid|csv|json")
    area = _area(options["--range"]) if "--range" in options else None
    return CalcRequest(arguments[0], area, format_name, "--formulas" in options, options.get("--out"))


def _parse_get(words):
    arguments, _ = split_words(words, (), ())
    _expect(len(arguments) >= 2, "get FILE CELL...")
    return GetRequest(arguments[0], [_cell(word) for word in arguments[1:]])


def _parse_set(words):
    arguments, _ = split_words(words, (), ())
    _expect(len(arguments) >= 2, "set FILE CELL=CONTENT...")
    return SetRequest(arguments[0], [_change(word) for word in arguments[1:]])


def _parse_copy(words):
    arguments, _ = split_words(words, (), ())
    _expect(len(arguments) == 3, "copy FILE AREA CELL")
    return CopyRequest(arguments[0], _area(arguments[1]), _cell(arguments[2]))


def _parse_check(words):
    arguments, _ = split_words(words, (), ())
    _expect(len(arguments) == 1, "check FILE")
    return CheckRequest(arguments[0])


_PARSERS = {
    "calc": _parse_calc,
    "get": _parse_get,
    "set": _parse_set,
    "copy": _parse_copy,
    "check": _parse_check,
}


def _expect(condition, usage):
    if not condition:
        raise UsageError(usage)


def _cell(text):
    cell = Cell.parse(text)
    _expect(cell is not None, f"{text} is not a cell")
    return cell


def _area(text):
    area = Area.parse(text)
    _expect(area is not None, f"{text} is not an area")
    return area


def _change(word):
    name, equals, content = word.partition("=")
    _expect(equals, "CELL=CONTENT")
    return _cell(name), content.strip(WHITE_SPACE)
