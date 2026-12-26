"""Reads and checks a command line."""
from model.dates import is_date
from model.values import (STATUSES, is_id, is_name, is_priority,
                          normalize_text, split_list, unique_ids, unique_names)
from query.nodes import Condition
from query.order import KEYS, SortKey
from query.parser import QueryError, everything, parse_query

COMMANDS = ["init", "new", "set", "say", "show", "list", "board", "agenda",
            "history", "batch"]


class UsageError(Exception):
    """The command line is wrong."""


class Change:
    """One FIELD=VALUE of `set`, already checked."""

    def __init__(self, field: str, text: str, names: list[str], ids: list[int]):
        self.field = field
        self.text = text
        self.names = names
        self.ids = ids


class Request:
    def __init__(self, command: str):
        self.command = command
        self.store = "issues"
        self.text = ""
        self.number = 0
        self.changes: list[Change] = []
        self.people: list[str] = []
        self.labels: list[str] = []
        self.by = ""
        self.day = ""
        self.priority = 3
        self.owner = ""
        self.due = ""
        self.person = ""
        self.first_day = ""
        self.last_day = ""
        self.last = 0
        self.format = ""
        self.group = "status"
        self.query: Condition = everything()
        self.sort: list[SortKey] = []


def allowed_options(command: str) -> list[str]:
    allowed = ["--store"]
    if command == "init":
        allowed += ["--people", "--labels"]
    elif command == "new":
        allowed += ["--by", "--on", "--priority", "--owner", "--labels", "--due"]
    elif command == "set" or command == "say":
        allowed += ["--by", "--on"]
    elif command == "show":
        allowed += ["--format"]
    elif command == "list":
        allowed += ["--sort", "--format"]
    elif command == "board":
        allowed += ["--by"]
    elif command == "agenda":
        allowed += ["--on"]
    elif command == "history":
        allowed += ["--person", "--from", "--to", "--last", "--format"]
    return allowed


def read_text(value: str) -> str:
    text = normalize_text(value)
    if text == "":
        raise UsageError("empty text")
    return text


def read_person(value: str) -> str:
    if not is_name(value):
        raise UsageError("bad name " + value)
    return value


def read_names(value: str) -> list[str]:
    return [read_person(part) for part in split_list(value)]


def read_id(value: str) -> int:
    if not is_id(value):
        raise UsageError("bad number " + value)
    return int(value)


def read_priority(value: str) -> int:
    if not is_priority(value):
        raise UsageError("bad priority " + value)
    return int(value)


def read_date(value: str) -> str:
    if not is_date(value):
        raise UsageError("bad date")
    return value


def read_change(word: str) -> Change:
    equals = word.find("=")
    if equals < 0:
        raise UsageError("FIELD=VALUE expected")
    field = word[:equals]
    value = word[equals + 1:].strip()
    change = Change(field, value, [], [])
    if field == "title":
        change.text = read_text(value)
    elif field == "priority":
        read_priority(value)
    elif field == "owner":
        if value != "":
            read_person(value)
    elif field == "labels":
        change.names = unique_names(read_names(value))
    elif field == "status":
        if value not in STATUSES:
            raise UsageError("unknown status")
    elif field == "due":
        if value != "":
            read_date(value)
    elif field == "needs":
        change.ids = unique_ids([read_id(part) for part in split_list(value)])
    else:
        raise UsageError("unknown field " + field)
    return change


def read_sort(value: str) -> list[SortKey]:
    keys: list[SortKey] = []
    for part in split_list(value):
        descending = part.endswith(":desc")
        name = part[:-5] if descending else part
        if name not in KEYS:
            raise UsageError("unknown sort key")
        keys.append(SortKey(name, descending))
    return keys


def read_format(command: str, value: str) -> str:
    formats = ["text", "markdown", "json"]
    if command == "list":
        formats = ["table", "csv", "json"]
    elif command == "history":
        formats = ["text", "markdown", "json", "summary"]
    if value not in formats:
        raise UsageError("unknown format")
    return value


def read_option(request: Request, option: str, value: str) -> None:
    command = request.command
    if option == "--store":
        request.store = value
    elif option == "--people":
        request.people = read_names(value)
        if len(request.people) == 0 or len(set(request.people)) != len(request.people):
            raise UsageError("bad people")
    elif option == "--labels":
        request.labels = read_names(value)
        if command == "init" and len(set(request.labels)) != len(request.labels):
            raise UsageError("label named twice")
        if command != "init":
            request.labels = unique_names(request.labels)
    elif option == "--by" and command == "board":
        if value not in ["status", "priority", "owner", "label"]:
            raise UsageError("unknown grouping")
        request.group = value
    elif option == "--by":
        request.by = read_person(value)
    elif option == "--on":
        request.day = read_date(value)
    elif option == "--due":
        request.due = read_date(value)
    elif option == "--priority":
        request.priority = read_priority(value)
    elif option == "--owner":
        request.owner = read_person(value)
    elif option == "--person":
        request.person = read_person(value)
    elif option == "--from":
        request.first_day = read_date(value)
    elif option == "--to":
        request.last_day = read_date(value)
    elif option == "--last":
        request.last = read_id(value)
    elif option == "--sort":
        request.sort = read_sort(value)
    else:
        request.format = read_format(command, value)


def read_arguments(request: Request, arguments: list[str]) -> None:
    command = request.command
    count = len(arguments)
    if command == "batch":
        fits = count == 0
    elif command == "set":
        fits = count >= 2
    elif command == "say":
        fits = count == 2
    elif command in ["list", "board", "agenda", "history"]:
        fits = count <= 1
    else:
        fits = count == 1
    if not fits:
        raise UsageError("wrong number of arguments")
    if command == "init" or command == "new":
        request.text = read_text(arguments[0])
    elif command == "set":
        request.number = read_id(arguments[0])
        request.changes = [read_change(word) for word in arguments[1:]]
    elif command == "say":
        request.number = read_id(arguments[0])
        request.text = read_text(arguments[1])
    elif command == "show":
        request.number = read_id(arguments[0])
    elif count == 1:
        try:
            request.query = parse_query(arguments[0])
        except QueryError as problem:
            raise UsageError(str(problem))


def parse_command_line(words: list[str]) -> Request:
    if len(words) == 0 or words[0] not in COMMANDS:
        raise UsageError("unknown or missing command")
    request = Request(words[0])
    allowed = allowed_options(request.command)
    arguments: list[str] = []
    given: list[str] = []
    index = 1
    while index < len(words):
        word = words[index]
        if word.startswith("-"):
            if word not in allowed or index + 1 >= len(words):
                raise UsageError("bad option " + word)
            read_option(request, word, words[index + 1])
            given.append(word)
            index += 2
        else:
            arguments.append(word)
            index += 1
    required: list[str] = []
    if request.command == "init":
        required = ["--people"]
    elif request.command in ["new", "set", "say"]:
        required = ["--by", "--on"]
    elif request.command == "agenda":
        required = ["--on"]
    for option in required:
        if option not in given:
            raise UsageError("missing " + option)
    if request.first_day != "" and request.last_day != "":
        if request.first_day > request.last_day:
            raise UsageError("--from is after --to")
    read_arguments(request, arguments)
    return request
