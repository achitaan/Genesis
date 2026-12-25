"""Reads the command line; everything wrong with it is found here."""

from errors import UsageError
from project.rules import Edit
from project.values import (
    PRIORITIES,
    STATUSES,
    is_date,
    is_id,
    is_word,
    normalize,
    parse_ids,
    parse_words,
)
from queries.conditions import Condition
from queries.parser import parse_query
from queries.sorting import SortKey, parse_sort_keys
from reports.history import HistoryFilter

ANY_NUMBER = -1
FORMATS: dict[str, list[str]] = {
    "show": ["text", "markdown", "json"],
    "list": ["table", "csv", "json"],
    "history": ["text", "markdown", "json", "summary"],
}
GROUPINGS = ["status", "priority", "owner", "label"]


class CommandForm:
    """The arguments and options that a command takes besides --store."""

    def __init__(self, least: int, most: int, required: list[str], optional: list[str]) -> None:
        self.least = least
        self.most = most
        self.required = required
        self.optional = optional


COMMANDS: dict[str, CommandForm] = {
    "init": CommandForm(1, 1, ["--people"], ["--labels"]),
    "new": CommandForm(1, 1, ["--by", "--on"], ["--priority", "--owner", "--due", "--labels"]),
    "set": CommandForm(2, ANY_NUMBER, ["--by", "--on"], []),
    "say": CommandForm(2, 2, ["--by", "--on"], []),
    "show": CommandForm(1, 1, [], ["--format"]),
    "list": CommandForm(0, 1, [], ["--sort", "--format"]),
    "board": CommandForm(0, 1, [], ["--by"]),
    "agenda": CommandForm(0, 1, ["--on"], []),
    "history": CommandForm(0, 1, [], ["--person", "--from", "--to", "--last", "--format"]),
    "batch": CommandForm(0, 0, [], []),
}


class Request:
    """A command line that has the right form."""

    def __init__(self, command: str) -> None:
        self.command = command
        self.folder = "issues"
        self.text = ""  # the NAME, TITLE or TEXT
        self.number = 0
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
        self.grouping = "status"
        self.history = HistoryFilter()


def parse_command_line(words: list[str]) -> Request:
    if not words:
        raise UsageError("a command is missing")
    command = words[0]
    if command not in COMMANDS:
        raise UsageError("unknown command " + command)
    form = COMMANDS[command]
    request = Request(command)
    arguments: list[str] = []
    given: list[str] = []
    position = 1
    while position < len(words):
        word = words[position]
        position += 1
        if not word.startswith("-"):
            arguments.append(word)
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
    elif option == "--on":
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
        request.history.person = required_person(value)
    elif option == "--from":
        request.history.first_day = required_date(value)
    elif option == "--to":
        request.history.last_day = required_date(value)
    elif option == "--last":
        if not is_id(value):
            raise UsageError("not a number from 1 to 9999: " + value)
        request.history.last = int(value)


def set_by(request: Request, value: str) -> None:
    """--by is the grouping of a board and a person everywhere else."""
    if request.command == "board":
        if value not in GROUPINGS:
            raise UsageError("cannot group by " + value)
        request.grouping = value
    else:
        request.person = required_person(value)


def required_person(text: str) -> str:
    if not is_word(text):
        raise UsageError("not a person: " + text)
    return text


def required_date(text: str) -> str:
    if not is_date(text):
        raise UsageError("not a date: " + text)
    return text


def required_words(text: str) -> list[str]:
    words = parse_words(text)
    if words is None:
        raise UsageError("not a list of names: " + text)
    return words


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
    elif command in ["list", "board", "agenda", "history"]:
        if arguments:
            request.query = parse_query(arguments[0])
        limits = request.history
        if limits.last_day != "" and limits.first_day > limits.last_day:
            raise UsageError("--from is later than --to")
    elif command != "batch":
        if not is_id(arguments[0]):
            raise UsageError("not an ID: " + arguments[0])
        request.number = int(arguments[0])
        if command == "say":
            request.text = required_text(arguments[1])
        elif command == "set":
            request.edits = [parse_edit(argument) for argument in arguments[1:]]


def required_text(text: str) -> str:
    result = normalize(text)
    if result == "":
        raise UsageError("a text is empty")
    return result


def parse_edit(argument: str) -> Edit:
    sign = argument.find("=")
    if sign < 0:
        raise UsageError("not of the form FIELD=VALUE: " + argument)
    field = argument[:sign]
    value = argument[sign + 1:].strip()
    if field == "title":
        return Edit(field, required_text(value))
    if field == "labels":
        return Edit(field, ", ".join(sorted(set(required_words(value)))))
    if field == "needs":
        ids = parse_ids(value)
        if ids is None:
            raise UsageError("not a list of IDs: " + value)
        return Edit(field, ", ".join([str(number) for number in ids]))
    allowed = False
    if field == "status":
        allowed = value in STATUSES
    elif field == "priority":
        allowed = value in PRIORITIES
    elif field == "owner":
        allowed = value == "" or is_word(value)
    elif field == "due":
        allowed = value == "" or is_date(value)
    if not allowed:
        raise UsageError("not a field with a right value: " + argument)
    return Edit(field, value)
