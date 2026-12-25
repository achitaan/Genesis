"""The commands that only read the store."""

from arguments import Arguments
from commands.common import expect_count, find_issues, query_argument, reported_issues
from errors import Refused
from query.sorting import check_sort_keys, parse_sort_keys, sort_issues
from reports.agenda import agenda
from reports.board import board, check_grouping, read_grouping
from reports.listing import list_issues
from reports.show import show_issue
from store import load_project
from values import read_choice, read_date, read_id


def run_show(folder: str, arguments: Arguments) -> None:
    expect_count(arguments, 1, 1)
    number = read_id(arguments.positional[0])
    form = read_choice(arguments.optional("--format", "text"), ["text", "markdown", "json"])
    project = load_project(folder)
    if not project.has_issue(number):
        raise Refused(f"no issue {number}")
    print("\n".join(show_issue(project, project.issue(number), form)))


def run_list(folder: str, arguments: Arguments) -> None:
    condition = query_argument(arguments)
    keys = parse_sort_keys(arguments.optional("--sort", "id"))
    form = read_choice(arguments.optional("--format", "table"), ["table", "csv", "json"])
    project = load_project(folder)
    found = reported_issues(project, condition, arguments)
    check_sort_keys(project, keys)
    issues = sort_issues(project, found, keys)
    print("\n".join(list_issues(project, issues, form)))


def run_board(folder: str, arguments: Arguments) -> None:
    condition = query_argument(arguments)
    field = read_grouping(arguments.optional("--by", "status"))
    project = load_project(folder)
    found = reported_issues(project, condition, arguments)
    check_grouping(project, field)
    print("\n".join(board(project, found, field)))


def run_agenda(folder: str, arguments: Arguments) -> None:
    condition = query_argument(arguments)
    day = read_date(arguments.required("--on"))
    project = load_project(folder)
    print("\n".join(agenda(project, find_issues(project, condition), day)))
