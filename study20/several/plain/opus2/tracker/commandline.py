"""The command line: every command becomes a request that has been checked."""

from dataclasses import dataclass
from typing import Callable

from arguments import split_words
from errors import UsageError
from query.parser import everything, parse_query
from query.sorting import parse_sort_keys
from reports.board import GROUPINGS
from reports.listing import LIST_FORMATS
from reports.show import SHOW_FORMATS
from rules.fields import parse_change
from values import (
    NOBODY, parse_date, parse_distinct_names, parse_name, parse_name_set, parse_number,
    parse_people, parse_priority, parse_text,
)

DEFAULT_STORE = "issues"
STORE_OPTION = "--store"


@dataclass
class InitRequest:
    name: str
    people: list
    labels: list


@dataclass
class NewRequest:
    title: str
    person: str
    day: str
    priority: int
    owner: str
    labels: list


@dataclass
class SetRequest:
    id: int
    changes: list  # of (field, value)
    person: str
    day: str


@dataclass
class SayRequest:
    id: int
    text: str
    person: str
    day: str


@dataclass
class ShowRequest:
    id: int
    format: str


@dataclass
class ListRequest:
    condition: Callable
    sort_keys: list
    format: str


@dataclass
class BoardRequest:
    condition: Callable
    grouping: str


@dataclass
class BatchRequest:
    pass


def parse_command_line(words):
    """The request and the folder of the project, None if it is not given."""
    if not words:
        raise UsageError("a command is missing")
    command, *rest = words
    if command not in _COMMANDS:
        raise UsageError(f"unknown command {command}")
    build, options = _COMMANDS[command]
    arguments, given = split_words(rest, (*options, STORE_OPTION), ())
    return build(arguments, _Options(given)), given.get(STORE_OPTION)


class _Options:
    """The options given; their values are read when they are asked for."""

    def __init__(self, given):
        self._given = given

    def required(self, name, parse):
        if name not in self._given:
            raise UsageError(f"{name} is missing")
        return _parsed(parse, self._given[name])

    def optional(self, name, parse, default):
        return self.required(name, parse) if name in self._given else default

    def choice(self, name, choices, default):
        value = self._given.get(name, default)
        _expect(value in choices, f"{name} {'|'.join(choices)}")
        return value


def _parsed(parse, text):
    try:
        return parse(text)
    except ValueError as error:
        raise UsageError(str(error)) from None


def _expect(condition, usage):
    if not condition:
        raise UsageError(usage)


def _init(arguments, options):
    _expect(len(arguments) == 1, "init NAME --people P,P...")
    return InitRequest(
        name=_parsed(parse_text, arguments[0]),
        people=options.required("--people", parse_people),
        labels=options.optional("--labels", parse_distinct_names, []),
    )


def _new(arguments, options):
    _expect(len(arguments) == 1, "new TITLE --by P --on DATE")
    return NewRequest(
        title=_parsed(parse_text, arguments[0]),
        person=options.required("--by", parse_name),
        day=options.required("--on", parse_date),
        priority=options.optional("--priority", parse_priority, 3),
        owner=options.optional("--owner", parse_name, NOBODY),
        labels=options.optional("--labels", parse_name_set, []),
    )


def _set(arguments, options):
    _expect(len(arguments) >= 2, "set ID FIELD=VALUE... --by P --on DATE")
    return SetRequest(
        id=_parsed(parse_number, arguments[0]),
        changes=[_parsed(parse_change, argument) for argument in arguments[1:]],
        person=options.required("--by", parse_name),
        day=options.required("--on", parse_date),
    )


def _say(arguments, options):
    _expect(len(arguments) == 2, "say ID TEXT --by P --on DATE")
    return SayRequest(
        id=_parsed(parse_number, arguments[0]),
        text=_parsed(parse_text, arguments[1]),
        person=options.required("--by", parse_name),
        day=options.required("--on", parse_date),
    )


def _show(arguments, options):
    _expect(len(arguments) == 1, "show ID")
    return ShowRequest(_parsed(parse_number, arguments[0]), options.choice("--format", SHOW_FORMATS, "text"))


def _list(arguments, options):
    return ListRequest(
        condition=_condition(arguments),
        sort_keys=options.optional("--sort", parse_sort_keys, []),
        format=options.choice("--format", LIST_FORMATS, "table"),
    )


def _board(arguments, options):
    return BoardRequest(_condition(arguments), options.choice("--by", GROUPINGS, "status"))


def _condition(arguments):
    _expect(len(arguments) <= 1, "there is only one QUERY")
    return parse_query(arguments[0]) if arguments else everything


def _batch(arguments, options):
    _expect(not arguments, "batch has no arguments")
    return BatchRequest()


# For each command how its request is built, and its options besides --store.
_COMMANDS = {
    "init": (_init, ("--people", "--labels")),
    "new": (_new, ("--by", "--on", "--priority", "--owner", "--labels")),
    "set": (_set, ("--by", "--on")),
    "say": (_say, ("--by", "--on")),
    "show": (_show, ("--format",)),
    "list": (_list, ("--sort", "--format")),
    "board": (_board, ("--by",)),
    "batch": (_batch, ()),
}
