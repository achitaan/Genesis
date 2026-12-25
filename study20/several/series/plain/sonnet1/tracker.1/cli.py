"""Reads command lines, starts the commands and runs batches."""

import sys

import changes
from arguments import Arguments, split_arguments, split_line
from errors import Refused, StoreError, UsageError
from model import Issue, Project
from query.conditions import Condition, Everything
from query.parser import parse_query
from query.sorting import parse_sort_keys, sort_issues
from reports.agenda import agenda
from reports.board import board
from reports.listing import list_issues
from reports.show import show_issue
from store import load_project
from values import (
    read_choice,
    read_date,
    read_different_names,
    read_id,
    read_name,
    read_priority,
    read_sorted_names,
    read_text,
)

DONE = 0
WRONG_USAGE = 2
WRONG_STORE = 3
REFUSED = 4

STORE_OPTION = "--store"
DEFAULT_STORE = "issues"

# The options of each command besides --store.
COMMAND_OPTIONS = {
    "init": ["--people", "--labels"],
    "new": ["--by", "--on", "--priority", "--owner", "--labels", "--due"],
    "set": ["--by", "--on"],
    "say": ["--by", "--on"],
    "show": ["--format"],
    "list": ["--sort", "--format"],
    "board": ["--by"],
    "agenda": ["--on"],
    "batch": [],
}


def _expect_count(arguments: Arguments, least: int, most: int) -> None:
    if not least <= len(arguments.positional) <= most:
        raise UsageError("wrong number of arguments")


def _run_init(folder: str, arguments: Arguments) -> None:
    _expect_count(arguments, 1, 1)
    name = read_text(arguments.positional[0])
    people = read_different_names(arguments.required("--people"))
    if not people:
        raise UsageError("a project needs people")
    labels = read_different_names(arguments.optional("--labels", ""))
    changes.init(folder, name, people, labels)


def _run_new(folder: str, arguments: Arguments) -> None:
    _expect_count(arguments, 1, 1)
    title = read_text(arguments.positional[0])
    person = read_name(arguments.required("--by"))
    day = read_date(arguments.required("--on"))
    priority = read_priority(arguments.optional("--priority", "3"))
    owner = ""
    if "--owner" in arguments.options:
        owner = read_name(arguments.options["--owner"])
    labels = read_sorted_names(arguments.optional("--labels", ""))
    due = ""
    if "--due" in arguments.options:
        due = read_date(arguments.options["--due"])
    changes.new(folder, title, person, day, priority, owner, labels, due)


def _run_set(folder: str, arguments: Arguments) -> None:
    if len(arguments.positional) < 2:
        raise UsageError("too few arguments")
    number = read_id(arguments.positional[0])
    wanted = [changes.read_change(text) for text in arguments.positional[1:]]
    person = read_name(arguments.required("--by"))
    day = read_date(arguments.required("--on"))
    changes.set_fields(folder, number, wanted, person, day)


def _run_say(folder: str, arguments: Arguments) -> None:
    _expect_count(arguments, 2, 2)
    number = read_id(arguments.positional[0])
    text = read_text(arguments.positional[1])
    person = read_name(arguments.required("--by"))
    day = read_date(arguments.required("--on"))
    changes.say(folder, number, text, person, day)


def _run_show(folder: str, arguments: Arguments) -> None:
    _expect_count(arguments, 1, 1)
    number = read_id(arguments.positional[0])
    form = read_choice(arguments.optional("--format", "text"), ["text", "markdown", "json"])
    project = load_project(folder)
    if not project.has_issue(number):
        raise Refused(f"no issue {number}")
    print("\n".join(show_issue(project, project.issue(number), form)))


def _query_argument(arguments: Arguments) -> Condition:
    _expect_count(arguments, 0, 1)
    if arguments.positional:
        return parse_query(arguments.positional[0])
    return Everything()


def _find(project: Project, condition: Condition) -> list[Issue]:
    return [issue for issue in project.issues if condition.holds(issue, project)]


def _run_list(folder: str, arguments: Arguments) -> None:
    condition = _query_argument(arguments)
    keys = parse_sort_keys(arguments.optional("--sort", "id"))
    form = read_choice(arguments.optional("--format", "table"), ["table", "csv", "json"])
    issues = _find(load_project(folder), condition)
    print("\n".join(list_issues(sort_issues(issues, keys), form)))


def _run_board(folder: str, arguments: Arguments) -> None:
    condition = _query_argument(arguments)
    fields = ["status", "priority", "owner", "label"]
    field = read_choice(arguments.optional("--by", "status"), fields)
    project = load_project(folder)
    print("\n".join(board(project, _find(project, condition), field)))


def _run_agenda(folder: str, arguments: Arguments) -> None:
    condition = _query_argument(arguments)
    day = read_date(arguments.required("--on"))
    project = load_project(folder)
    print("\n".join(agenda(project, _find(project, condition), day)))


def _start_command(command: str, folder: str, arguments: Arguments) -> None:
    if command == "init":
        _run_init(folder, arguments)
    elif command == "new":
        _run_new(folder, arguments)
    elif command == "set":
        _run_set(folder, arguments)
    elif command == "say":
        _run_say(folder, arguments)
    elif command == "show":
        _run_show(folder, arguments)
    elif command == "list":
        _run_list(folder, arguments)
    elif command == "agenda":
        _run_agenda(folder, arguments)
    else:
        _run_board(folder, arguments)


def _run_batch_line(folder: str, line: str) -> None:
    words = split_line(line)
    if not words or words[0] not in COMMAND_OPTIONS or words[0] == "batch":
        raise UsageError("unknown command")
    # Without --store among the options, using it is wrong.
    arguments = split_arguments(words[1:], COMMAND_OPTIONS[words[0]])
    _start_command(words[0], folder, arguments)


def _report(error: Exception) -> int:
    """Prints what a failed command has to print and returns its status."""
    if isinstance(error, UsageError):
        print(f"wrong usage: {error}", file=sys.stderr)
        return WRONG_USAGE
    if isinstance(error, StoreError):
        print(error)
        return WRONG_STORE
    print(f"refused: {error}")
    return REFUSED


def _run_batch(folder: str) -> int:
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        try:
            _run_batch_line(folder, text)
        except (UsageError, StoreError, Refused) as error:
            status = _report(error)
            print(f"stopped at line {number}")
            return status
    return DONE


def _run_words(words: list[str]) -> int:
    if not words or words[0] not in COMMAND_OPTIONS:
        raise UsageError("unknown or missing command")
    command = words[0]
    arguments = split_arguments(words[1:], COMMAND_OPTIONS[command] + [STORE_OPTION])
    folder = arguments.optional(STORE_OPTION, DEFAULT_STORE)
    if command == "batch":
        _expect_count(arguments, 0, 0)
        return _run_batch(folder)
    _start_command(command, folder, arguments)
    return DONE


def run(words: list[str]) -> int:
    """Runs the program with these arguments and returns its exit status."""
    try:
        return _run_words(words)
    except (UsageError, StoreError, Refused) as error:
        return _report(error)
