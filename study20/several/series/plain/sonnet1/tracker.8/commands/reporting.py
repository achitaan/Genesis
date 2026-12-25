"""The commands that report what has happened: `history` and `hours`."""

from arguments import Arguments
from commands.common import query_argument, reported_issues
from errors import Refused, UsageError
from reports.history import history_report
from reports.hours import GROUPINGS, hours_report
from selection import Selection
from store import load_project
from values import read_choice, read_date, read_id, read_name


def _day_range(arguments: Arguments) -> Selection:
    """A selection of the days that --from and --to say."""
    selection = Selection()
    options = arguments.options
    if "--from" in options:
        selection.first_day = read_date(options["--from"])
    if "--to" in options:
        selection.last_day = read_date(options["--to"])
    if selection.first_day and selection.last_day and selection.first_day > selection.last_day:
        raise UsageError("--from is later than --to")
    return selection


def run_history(folder: str, arguments: Arguments) -> None:
    condition = query_argument(arguments)
    selection = _day_range(arguments)
    if "--person" in arguments.options:
        selection.person = read_name(arguments.options["--person"])
    if "--last" in arguments.options:
        selection.last = read_id(arguments.options["--last"])
    formats = ["text", "markdown", "json", "summary"]
    form = read_choice(arguments.optional("--format", "text"), formats)
    project = load_project(folder)
    issues = reported_issues(project, condition, arguments)
    if selection.person and selection.person not in project.people:
        raise Refused(f"unknown person {selection.person}")
    entries = selection.entries(issues)
    print("\n".join(history_report(project, entries, form)))


def run_hours(folder: str, arguments: Arguments) -> None:
    condition = query_argument(arguments)
    selection = _day_range(arguments)
    grouping = read_choice(arguments.optional("--by", "person"), GROUPINGS)
    form = read_choice(arguments.optional("--format", "table"), ["table", "csv"])
    project = load_project(folder)
    entries = selection.entries(reported_issues(project, condition, arguments))
    print("\n".join(hours_report(project, entries, grouping, form)))
