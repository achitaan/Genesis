"""Reads and checks a command line."""
from field_changes import read_change, read_own_value
from options import FLAGS, allowed_options, read_flag, read_option
from query.parser import QueryError, parse_query
from readers import (UsageError, read_field, read_id, read_ids, read_steps,
                     read_text, read_time)
from request import Request

COMMANDS = ["init", "new", "set", "say", "show", "list", "board", "agenda",
            "history", "field", "work", "hours", "steps", "archive",
            "restore", "batch"]


def read_arguments(request: Request, arguments: list[str]) -> None:
    command = request.command
    count = len(arguments)
    if command == "batch" or command == "archive":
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
    elif command == "restore":
        request.numbers = read_ids(arguments[0])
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
        if word in FLAGS and word in allowed:
            read_flag(request, word)
            index += 1
        elif word.startswith("-"):
            if word not in allowed or word in FLAGS or index + 1 >= len(words):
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
    elif request.command == "archive":
        required = ["--before"]
    for option in required:
        if option not in given:
            raise UsageError("missing " + option)
    if request.first_day != "" and request.last_day != "":
        if request.first_day > request.last_day:
            raise UsageError("--from is after --to")
    read_arguments(request, arguments)
    return request
