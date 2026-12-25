"""Reads the command line; everything wrong with it is found here."""

from arguments import (
    parse_edit,
    parse_own_edit,
    required_date,
    required_number,
    required_numbers,
    required_own_field,
    required_person,
    required_steps,
    required_text,
    required_time,
    required_words,
)
from errors import UsageError
from project.edits import Edit
from project.ownfields import OwnField, is_own_name
from project.values import PRIORITIES
from queries.conditions import Condition
from queries.parser import parse_query
from queries.sorting import SortKey, parse_sort_keys
from reports.board import GROUPINGS
from reports.entries import EntryFilter
from reports.hours import HOURS_GROUPINGS

ANY_NUMBER = -1
FORMATS: dict[str, list[str]] = {
    "show": ["text", "markdown", "json"],
    "list": ["table", "csv", "json"],
    "history": ["text", "markdown", "json", "summary"],
    "hours": ["table", "csv"],
}


class CommandForm:
    """The arguments and options that a command takes besides --store.

    The flags are options without a value.
    """

    def __init__(
        self, least: int, most: int, required: list[str], optional: list[str], flags: list[str]
    ) -> None:
        self.flags = flags
        self.least = least
        self.most = most
        self.required = required
        self.optional = optional


COMMANDS: dict[str, CommandForm] = {
    "init": CommandForm(1, 1, ["--people"], ["--labels"], []),
    "steps": CommandForm(1, 1, [], [], []),
    "field": CommandForm(2, 2, [], [], []),
    "new": CommandForm(
        1, ANY_NUMBER, ["--by", "--on"], ["--priority", "--owner", "--due", "--labels"], []
    ),
    "set": CommandForm(2, ANY_NUMBER, ["--by", "--on"], [], []),
    "say": CommandForm(2, 2, ["--by", "--on"], [], []),
    "work": CommandForm(2, 3, ["--by", "--on"], [], []),
    "show": CommandForm(1, 1, [], ["--format"], []),
    "list": CommandForm(0, 1, [], ["--sort", "--format"], ["--all"]),
    "board": CommandForm(0, 1, [], ["--by"], ["--all"]),
    "agenda": CommandForm(0, 1, ["--on"], [], []),
    "history": CommandForm(
        0, 1, [], ["--person", "--from", "--to", "--last", "--format"], ["--all"]
    ),
    "hours": CommandForm(0, 1, [], ["--by", "--from", "--to", "--format"], ["--all"]),
    "archive": CommandForm(0, 0, ["--before"], [], ["--dry-run"]),
    "restore": CommandForm(1, 1, [], [], []),
    "batch": CommandForm(0, 0, [], [], []),
}


class Request:
    """A command line that has the right form."""

    def __init__(self, command: str) -> None:
        self.command = command
        self.folder = "issues"
        self.text = ""  # the NAME, TITLE or TEXT
        self.numbers: list[int] = []
        self.steps: list[str] = []
        self.field = OwnField("", "", [])  # the one that `field` adds
        self.minutes = 0
        self.edits: list[Edit] = []
        self.query: Condition = Condition()
        self.sort_keys: list[SortKey] = []
        self.person = ""
        self.day = ""
        self.priority = "3"
        self.owner = ""
        self.due = ""
        self.people: list[str] = []
        self.labels: list[str] = []
        self.format = "text"
        self.flags: list[str] = []
        self.grouping = "status"
        self.events = EntryFilter()


def parse_command_line(words: list[str]) -> Request:
    if not words:
        raise UsageError("a command is missing")
    command = words[0]
    if command not in COMMANDS:
        raise UsageError("unknown command " + command)
    form = COMMANDS[command]
    request = Request(command)
    if command == "hours":
        request.grouping = "person"
        request.events.only_work = True
    arguments: list[str] = []
    given: list[str] = []
    position = 1
    while position < len(words):
        word = words[position]
        position += 1
        if not word.startswith("-"):
            arguments.append(word)
            continue
        if word in form.flags:
            request.flags.append(word)
            continue
        if word != "--store" and word not in form.required and word not in form.optional:
            raise UsageError("unknown option " + word)
        if position == len(words):
            raise UsageError("no value for " + word)
        set_option(request, word, words[position])
        given.append(word)
        position += 1
    for option in form.required:
        if option not in given:
            raise UsageError("the option is missing: " + option)
    if len(arguments) < form.least:
        raise UsageError("an argument is missing")
    if form.most != ANY_NUMBER and len(arguments) > form.most:
        raise UsageError("too many arguments")
    set_arguments(request, arguments)
    return request


def set_option(request: Request, option: str, value: str) -> None:
    if option == "--store":
        if value == "":
            raise UsageError("empty value for --store")
        request.folder = value
    elif option == "--by":
        set_by(request, value)
    elif option == "--on" or option == "--before":
        request.day = required_date(value)
    elif option == "--due":
        request.due = required_date(value)
    elif option == "--priority":
        if value not in PRIORITIES:
            raise UsageError("not a priority: " + value)
        request.priority = value
    elif option == "--owner":
        request.owner = required_person(value)
    elif option == "--people":
        request.people = required_words(value)
    elif option == "--labels":
        request.labels = required_words(value)
    elif option == "--sort":
        request.sort_keys = parse_sort_keys(value)
    elif option == "--format":
        if value not in FORMATS[request.command]:
            raise UsageError("unknown format " + value)
        request.format = value
    elif option == "--person":
        request.events.person = required_person(value)
    elif option == "--from":
        request.events.first_day = required_date(value)
    elif option == "--to":
        request.events.last_day = required_date(value)
    elif option == "--last":
        request.events.last = required_number(value)


def set_by(request: Request, value: str) -> None:
    """--by is the grouping of a report and a person everywhere else."""
    if request.command == "board":
        if value not in GROUPINGS and not is_own_name(value):
            raise UsageError("cannot group by " + value)
        request.grouping = value
    elif request.command == "hours":
        if value not in HOURS_GROUPINGS:
            raise UsageError("cannot group by " + value)
        request.grouping = value
    else:
        request.person = required_person(value)


def set_arguments(request: Request, arguments: list[str]) -> None:
    command = request.command
    if command == "init":
        request.text = required_text(arguments[0])
        if not request.people:
            raise UsageError("a project needs people")
        for names in [request.people, request.labels]:
            if len(set(names)) != len(names):
                raise UsageError("a name is given twice")
    elif command == "new":
        request.text = required_text(arguments[0])
        request.labels = sorted(set(request.labels))
        request.edits = [parse_own_edit(argument) for argument in arguments[1:]]
    elif command in ["list", "board", "agenda", "history", "hours"]:
        if arguments:
            request.query = parse_query(arguments[0])
        limits = request.events
        if limits.last_day != "" and limits.first_day > limits.last_day:
            raise UsageError("--from is later than --to")
    elif command == "steps":
        request.steps = required_steps(arguments[0])
    elif command == "field":
        request.field = required_own_field(arguments[0], arguments[1])
    elif command == "show":
        request.numbers = [required_number(arguments[0])]
    elif command == "work":
        request.numbers = [required_number(arguments[0])]
        request.minutes = required_time(arguments[1])
        if len(arguments) > 2:
            request.text = required_text(arguments[2])
    elif command == "restore":
        request.numbers = required_numbers(arguments[0])
    elif command == "say" or command == "set":
        request.numbers = required_numbers(arguments[0])
        if command == "say":
            request.text = required_text(arguments[1])
        else:
            request.edits = [parse_edit(argument) for argument in arguments[1:]]
