"""The command line: every command becomes a request that has been checked."""

import re
from dataclasses import dataclass

from arguments import split_words
from changes.report import REPORTS
from errors import UsageError
from sql.dialects import DIALECTS, Dialect

DIFF_FORMATS = (*REPORTS, "sql")
DEFAULT_FOLDER = "migrations"

_TITLE = re.compile("[a-z0-9_]+")


@dataclass
class CheckRequest:
    path: str


@dataclass
class FormatRequest:
    path: str


@dataclass
class SqlRequest:
    path: str
    dialect: Dialect


@dataclass
class DiffRequest:
    old_path: str
    new_path: str
    format: str
    down: bool
    dialect: Dialect


@dataclass
class MakeRequest:
    path: str
    title: str
    folder: str
    dry_run: bool
    dialect: Dialect


@dataclass
class LogRequest:
    folder: str


def parse_command_line(words):
    if not words:
        raise UsageError("a command is missing")
    command, *rest = words
    if command not in _PARSERS:
        raise UsageError(f"unknown command {command}")
    return _PARSERS[command](rest)


def _parse_check(words):
    (path,), _ = _split(words, "check FILE")
    return CheckRequest(path)


def _parse_format(words):
    (path,), _ = _split(words, "format FILE")
    return FormatRequest(path)


def _parse_sql(words):
    (path,), options = _split(words, "sql FILE", ("--dialect",))
    return SqlRequest(path, _dialect(options))


def _parse_diff(words):
    (old, new), options = _split(words, "diff OLD NEW", ("--format", "--dialect"), ("--down",))
    format_name = _choice(options, "--format", DIFF_FORMATS, "text")
    return DiffRequest(old, new, format_name, "--down" in options, _dialect(options))


def _parse_make(words):
    (path, title), options = _split(words, "make FILE TITLE", ("--dir", "--dialect"), ("--dry-run",))
    if not _TITLE.fullmatch(title):
        raise UsageError("TITLE is made of a-z, 0-9 and _")
    return MakeRequest(path, title, _folder(options), "--dry-run" in options, _dialect(options))


def _parse_log(words):
    _, options = _split(words, "log", ("--dir",))
    return LogRequest(_folder(options))


_PARSERS = {
    "check": _parse_check,
    "format": _parse_format,
    "sql": _parse_sql,
    "diff": _parse_diff,
    "make": _parse_make,
    "log": _parse_log,
}


def _split(words, usage, valued_options=(), flags=()):
    """The arguments, as many as `usage` has after the command, and the options."""
    arguments, options = split_words(words, valued_options, flags)
    if len(arguments) != len(usage.split()) - 1:
        raise UsageError(usage)
    return arguments, options


def _choice(options, name, choices, default):
    value = options.get(name, default)
    if value not in choices:
        raise UsageError(f"{name} {'|'.join(choices)}")
    return value


def _dialect(options):
    return DIALECTS[_choice(options, "--dialect", DIALECTS, "sqlite")]


def _folder(options):
    return options.get("--dir", DEFAULT_FOLDER)
