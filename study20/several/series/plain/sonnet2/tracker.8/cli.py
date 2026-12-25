"""Reads and checks a command line."""
from model.custom import define_field, is_field_name
from model.values import (are_steps, is_date, is_id, is_name, is_priority,
                          normalize_text, split_list, unique_ids, unique_names)
from model.worktime import parse_time
from query.order import KEYS, SortKey
from query.parser import QueryError, parse_query
from request import GROUPINGS, HOUR_GROUPINGS, SET_FIELDS, Change, Request


class UsageError(Exception):
    """The command line is wrong."""


class Command:
    """What a command accepts, besides --store, and how many arguments.

    The options of FLAGS take no value.
    """

    def __init__(self, options: list[str], required: list[str], fewest: int,
                 most: int, formats: list[str]):
        self.options = options
        self.required = required
        self.fewest = fewest
        self.most = most
        self.formats = formats


ANY_NUMBER = 1000000
FLAGS = ["--all", "--dry-run"]
BY_ON = ["--by", "--on"]

COMMANDS = {
    "init": Command(["--people", "--labels"], ["--people"], 1, 1, []),
    "field": Command([], [], 2, 2, []),
    "new": Command(BY_ON + ["--priority", "--owner", "--labels", "--due"], BY_ON, 1,
                   ANY_NUMBER, []),
    "set": Command(BY_ON, BY_ON, 2, ANY_NUMBER, []),
    "say": Command(BY_ON, BY_ON, 2, 2, []),
    "show": Command(["--format"], [], 1, 1, ["text", "markdown", "json"]),
    "list": Command(["--sort", "--format", "--all"], [], 0, 1, ["table", "csv", "json"]),
    "board": Command(["--by", "--all"], [], 0, 1, []),
    "agenda": Command(["--on"], ["--on"], 0, 1, []),
    "history": Command(["--person", "--from", "--to", "--last", "--format", "--all"], [], 0, 1,
                       ["text", "markdown", "json", "summary"]),
    "work": Command(BY_ON, BY_ON, 2, 3, []),
    "hours": Command(["--by", "--from", "--to", "--format", "--all"], [], 0, 1,
                     ["table", "csv"]),
    "steps": Command([], [], 1, 1, []),
    "archive": Command(["--before", "--dry-run"], ["--before"], 0, 0, []),
    "restore": Command([], [], 1, 1, []),
    "batch": Command([], [], 0, 0, []),
}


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


def read_ids(value: str) -> list[int]:
    """IDS: IDs and ranges A-B, separated by commas."""
    numbers: set[int] = set()
    for part in split_list(value):
        first, dash, last = part.partition("-")
        low = read_id(first)
        high = read_id(last) if dash else low
        if low > high:
            raise UsageError("bad range " + part)
        numbers.update(range(low, high + 1))
    if len(numbers) == 0:
        raise UsageError("no issue named")
    return sorted(numbers)


def read_priority(value: str) -> int:
    if not is_priority(value):
        raise UsageError("bad priority " + value)
    return int(value)


def read_date(value: str) -> str:
    if not is_date(value):
        raise UsageError("bad date")
    return value


def read_value(word: str) -> Change:
    """NAME=VALUE of an own field, as `new` takes it."""
    name, equals, value = word.partition("=")
    if not equals or not is_field_name(name):
        raise UsageError("NAME=VALUE expected")
    return Change(name, "=", value.strip(), [], [])


def read_change(word: str) -> Change:
    equals = word.find("=")
    if equals < 0:
        raise UsageError("FIELD=VALUE expected")
    field = word[:equals]
    value = word[equals + 1:].strip()
    if field.endswith("+") or field.endswith("-"):
        return read_step(field[:-1], field[-1] + "=", value)
    change = Change(field, "=", value, [], [])
    if field not in SET_FIELDS:
        if not is_field_name(field):
            raise UsageError("unknown field " + field)
    elif field == "title":
        change.text = read_text(value)
    elif field == "priority":
        read_priority(value)
    elif field == "owner":
        if value != "":
            read_person(value)
    elif field == "labels":
        change.names = unique_names(read_names(value))
    elif field == "due":
        if value != "":
            read_date(value)
    elif field == "status":
        if not is_name(value):
            raise UsageError("bad status")
    elif field == "needs":
        change.ids = unique_ids([read_id(part) for part in split_list(value)])
    return change


def read_step(field: str, operator: str, value: str) -> Change:
    """FIELD+=VALUE or FIELD-=VALUE."""
    change = Change(field, operator, value, [], [])
    if value == "":
        raise UsageError("empty value")
    if field == "labels":
        change.names = unique_names(read_names(value))
    elif field == "needs":
        change.ids = unique_ids([read_id(part) for part in split_list(value)])
    elif field == "priority":
        read_priority(value)
    elif field == "due":
        read_id(value)
    else:
        raise UsageError(operator + " does not fit " + field)
    return change


def read_sort(value: str) -> list[SortKey]:
    keys: list[SortKey] = []
    for part in split_list(value):
        descending = part.endswith(":desc")
        name = part[:-5] if descending else part
        if name not in KEYS and not is_field_name(name):
            raise UsageError("unknown sort key")
        keys.append(SortKey(name, descending))
    return keys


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
    elif option == "--by" and command == "hours":
        if value not in HOUR_GROUPINGS:
            raise UsageError("unknown grouping")
        request.group = value
    elif option == "--by" and command == "board":
        if value not in GROUPINGS and not is_field_name(value):
            raise UsageError("unknown grouping")
        request.group = value
    elif option == "--by":
        request.by = read_person(value)
    elif option == "--before":
        request.before = read_date(value)
    elif option == "--on":
        request.day = read_date(value)
    elif option == "--due":
        request.due = read_date(value)
    elif option == "--priority":
        request.priority = read_priority(value)
    elif option == "--owner":
        request.owner = read_person(value)
    elif option == "--sort":
        request.sort = read_sort(value)
    elif option == "--person":
        request.person = read_person(value)
    elif option == "--from":
        request.first_day = read_date(value)
    elif option == "--to":
        request.last_day = read_date(value)
    elif option == "--last":
        request.last = read_id(value)
    elif value in COMMANDS[command].formats:
        request.format = value
    else:
        raise UsageError("unknown format")


def read_definition(request: Request, name: str, kind: str) -> None:
    definition = define_field(name, split_list(kind))
    if not is_field_name(name) or definition is None:
        raise UsageError("bad field")
    request.definition = definition


def read_flag(request: Request, flag: str) -> None:
    if flag == "--all":
        request.include_archived = True
    else:
        request.dry_run = True


def read_arguments(request: Request, arguments: list[str]) -> None:
    command = request.command
    count = len(arguments)
    if not COMMANDS[command].fewest <= count <= COMMANDS[command].most:
        raise UsageError("wrong number of arguments")
    if command == "steps":
        request.steps = split_list(arguments[0])
        if not are_steps(request.steps):
            raise UsageError("bad steps")
    elif command == "field":
        read_definition(request, arguments[0], arguments[1])
    elif command == "init" or command == "new":
        request.text = read_text(arguments[0])
        request.changes = [read_value(word) for word in arguments[1:]]
    elif command == "set":
        request.numbers = read_ids(arguments[0])
        request.changes = [read_change(word) for word in arguments[1:]]
    elif command == "work":
        request.number = read_id(arguments[0])
        if parse_time(arguments[1]) is None:
            raise UsageError("bad time")
        request.time = arguments[1]
        if count == 3:
            request.text = read_text(arguments[2])
    elif command == "restore":
        request.numbers = read_ids(arguments[0])
    elif command == "say":
        request.numbers = read_ids(arguments[0])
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
    if request.command == "hours":
        request.group = "person"
    command = COMMANDS[request.command]
    allowed = ["--store"] + command.options
    arguments: list[str] = []
    given: list[str] = []
    index = 1
    while index < len(words):
        word = words[index]
        if word in FLAGS and word in allowed:
            read_flag(request, word)
            index += 1
        elif word.startswith("-"):
            if word not in allowed or index + 1 >= len(words):
                raise UsageError("bad option " + word)
            read_option(request, word, words[index + 1])
            given.append(word)
            index += 2
        else:
            arguments.append(word)
            index += 1
    for option in command.required:
        if option not in given:
            raise UsageError("missing " + option)
    if request.first_day != "" and request.last_day != "" and request.first_day > request.last_day:
        raise UsageError("--from is later than --to")
    read_arguments(request, arguments)
    return request
