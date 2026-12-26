"""Reads and checks a command line."""
from field_changes import Change, read_change, read_own_value
from model.own_fields import OwnField, is_field_name
from model.values import unique_names
from query.nodes import Condition
from query.order import SortKey
from query.parser import QueryError, everything, parse_query
from readers import (UsageError, read_date, read_field,
                     read_id, read_ids, read_names,
                     read_person, read_priority, read_sort, read_steps,
                     read_text, read_time)

COMMANDS = ["init", "new", "set", "say", "show", "list", "board", "agenda",
            "history", "field",
            "work", "hours",
            "steps", "batch"]


class Request:
    def __init__(self, command: str):
        self.command = command
        self.store = "issues"
        self.text = ""
        self.time = ""
        self.number = 0
        self.numbers: list[int] = []
        self.changes: list[Change] = []
        self.new_fields: list[OwnField] = []
        self.new_steps: list[str] = []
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
    elif command in ["set", "say", "work"]:
        allowed += ["--by", "--on"]
    elif command == "show":
        allowed += ["--format"]
    elif command == "list":
        allowed += ["--sort", "--format"]
    elif command == "board":
        allowed += ["--by"]
    elif command == "agenda":
        allowed += ["--on"]
    elif command == "hours":
        allowed += ["--by", "--from", "--to", "--format"]
    elif command == "history":
        allowed += ["--person", "--from", "--to", "--last", "--format"]
    return allowed


def read_format(command: str, value: str) -> str:
    formats = ["text", "markdown", "json"]
    if command == "list":
        formats = ["table", "csv", "json"]
    elif command == "hours":
        formats = ["table", "csv"]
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
            if not is_field_name(value):
                raise UsageError("unknown grouping")
        request.group = value
    elif option == "--by" and command == "hours":
        if value not in ["person", "issue", "label", "month"]:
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
    elif command == "new":
        fits = count >= 1
    elif command == "say" or command == "field":
        fits = count == 2
    elif command == "work":
        fits = count == 2 or count == 3
    elif command in ["list", "board", "agenda", "history", "hours"]:
        fits = count <= 1
    else:
        fits = count == 1
    if not fits:
        raise UsageError("wrong number of arguments")
    if command == "init" or command == "new":
        request.text = read_text(arguments[0])
        request.changes = [read_own_value(word) for word in arguments[1:]]
    elif command == "set":
        request.numbers = read_ids(arguments[0])
        request.changes = [read_change(word) for word in arguments[1:]]
    elif command == "work":
        request.number = read_id(arguments[0])
        request.time = read_time(arguments[1])
        if count == 3:
            request.text = read_text(arguments[2])
    elif command == "say":
        request.numbers = read_ids(arguments[0])
        request.text = read_text(arguments[1])
    elif command == "steps":
        request.new_steps = read_steps(arguments[0])
    elif command == "field":
        request.new_fields = [read_field(arguments[0], arguments[1])]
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
    if request.command == "hours":
        request.group = "person"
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
    elif request.command in ["new", "set", "say", "work"]:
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
