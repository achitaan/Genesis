"""The commands that only read the store."""

from arguments import Arguments
from commands.common import expect_count
from errors import Refused, UsageError
from selection import Selection
from model import Issue, Project
from query.conditions import Condition, Everything
from query.parser import parse_query
from query.sorting import check_sort_keys, parse_sort_keys, sort_issues
from reports.agenda import agenda
from reports.board import board, check_grouping, read_grouping
from reports.history import history_report
from reports.listing import list_issues
from reports.show import show_issue
from store import load_project
from values import read_choice, read_date, read_id, read_name


def run_show(folder: str, arguments: Arguments) -> None:
    expect_count(arguments, 1, 1)
    number = read_id(arguments.positional[0])
    form = read_choice(arguments.optional("--format", "text"), ["text", "markdown", "json"])
    project = load_project(folder)
    if not project.has_issue(number):
        raise Refused(f"no issue {number}")
    print("\n".join(show_issue(project, project.issue(number), form)))


def _query_argument(arguments: Arguments) -> Condition:
    expect_count(arguments, 0, 1)
    if arguments.positional:
        return parse_query(arguments.positional[0])
    return Everything()


def _find(project: Project, condition: Condition) -> list[Issue]:
    """The issues the query finds; refuses one that does not go with the project."""
    condition.check(project)
    return [issue for issue in project.issues if condition.holds(issue, project)]


def run_list(folder: str, arguments: Arguments) -> None:
    condition = _query_argument(arguments)
    keys = parse_sort_keys(arguments.optional("--sort", "id"))
    form = read_choice(arguments.optional("--format", "table"), ["table", "csv", "json"])
    project = load_project(folder)
    found = _find(project, condition)
    check_sort_keys(project, keys)
    issues = sort_issues(project, found, keys)
    print("\n".join(list_issues(project, issues, form)))


def run_board(folder: str, arguments: Arguments) -> None:
    condition = _query_argument(arguments)
    field = read_grouping(arguments.optional("--by", "status"))
    project = load_project(folder)
    found = _find(project, condition)
    check_grouping(project, field)
    print("\n".join(board(project, found, field)))


def run_agenda(folder: str, arguments: Arguments) -> None:
    condition = _query_argument(arguments)
    day = read_date(arguments.required("--on"))
    project = load_project(folder)
    print("\n".join(agenda(project, _find(project, condition), day)))


def _selection(arguments: Arguments) -> Selection:
    """The options of `history` that say which events are wanted."""
    selection = Selection()
    options = arguments.options
    if "--person" in options:
        selection.person = read_name(options["--person"])
    if "--from" in options:
        selection.first_day = read_date(options["--from"])
    if "--to" in options:
        selection.last_day = read_date(options["--to"])
    if "--last" in options:
        selection.last = read_id(options["--last"])
    if selection.first_day and selection.last_day and selection.first_day > selection.last_day:
        raise UsageError("--from is later than --to")
    return selection


def run_history(folder: str, arguments: Arguments) -> None:
    condition = _query_argument(arguments)
    selection = _selection(arguments)
    formats = ["text", "markdown", "json", "summary"]
    form = read_choice(arguments.optional("--format", "text"), formats)
    project = load_project(folder)
    issues = _find(project, condition)
    if selection.person and selection.person not in project.people:
        raise Refused(f"unknown person {selection.person}")
    entries = selection.entries(issues)
    print("\n".join(history_report(project, entries, form)))
