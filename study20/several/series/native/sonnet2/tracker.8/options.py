"""The options of the commands."""
from model.own_fields import is_field_name
from model.values import unique_names
from readers import (UsageError, read_date, read_id, read_names, read_person,
                     read_priority, read_sort)
from request import Request

FLAGS = ["--all", "--dry-run"]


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
        allowed += ["--sort", "--format", "--all"]
    elif command == "board":
        allowed += ["--by", "--all"]
    elif command == "agenda":
        allowed += ["--on"]
    elif command == "hours":
        allowed += ["--by", "--from", "--to", "--format", "--all"]
    elif command == "history":
        allowed += ["--person", "--from", "--to", "--last", "--format", "--all"]
    elif command == "archive":
        allowed += ["--before", "--dry-run"]
    return allowed


def read_flag(request: Request, flag: str) -> None:
    """An option without a value."""
    if flag == "--all":
        request.all = True
    else:
        request.dry_run = True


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
