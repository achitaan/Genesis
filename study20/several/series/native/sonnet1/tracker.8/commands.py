"""One function for each command: reads its arguments and carries it out."""

import archive
import changes
import journal
from arguments import Arguments
from edits import read_change
from errors import Refused, UsageError
from fields import WORDS, is_field_name
from model import Issue, Project
from query.conditions import Condition, Everything
from query.parser import parse_query
from query.sorting import check_sort_keys, parse_sort_keys, sort_issues
from reports.agenda import agenda
from reports.board import board
from reports.history import show_history
from reports.hours import show_hours
from reports.listing import list_issues
from reports.show import show_issue
from store import load_project
from values import (
    read_assignment,
    read_choice,
    read_count,
    read_date,
    read_different_names,
    read_field,
    read_id,
    read_id_list,
    read_name,
    read_priority,
    read_sorted_names,
    read_steps,
    read_text,
    read_time,
)
from worktime import minutes_of_event


def _expect_count(arguments: Arguments, least: int, most: int) -> None:
    if not least <= len(arguments.positional) <= most:
        raise UsageError("wrong number of arguments")


def run_init(folder: str, arguments: Arguments) -> None:
    _expect_count(arguments, 1, 1)
    name = read_text(arguments.positional[0])
    people = read_different_names(arguments.required("--people"))
    if not people:
        raise UsageError("a project needs people")
    labels = read_different_names(arguments.optional("--labels", ""))
    changes.init(folder, name, people, labels)


def run_steps(folder: str, arguments: Arguments) -> None:
    _expect_count(arguments, 1, 1)
    changes.set_steps(folder, read_steps(arguments.positional[0]))


def run_field(folder: str, arguments: Arguments) -> None:
    _expect_count(arguments, 2, 2)
    changes.add_field(folder, read_field(arguments.positional[0], arguments.positional[1]))


def run_new(folder: str, arguments: Arguments) -> None:
    if not arguments.positional:
        raise UsageError("a title is missing")
    title = read_text(arguments.positional[0])
    assignments = [read_assignment(text) for text in arguments.positional[1:]]
    person = read_name(arguments.required("--by"))
    day = read_date(arguments.required("--on"))
    priority = read_priority(arguments.optional("--priority", "3"))
    owner = ""
    if "--owner" in arguments.options:
        owner = read_name(arguments.options["--owner"])
    due = ""
    if "--due" in arguments.options:
        due = read_date(arguments.options["--due"])
    labels = read_sorted_names(arguments.optional("--labels", ""))
    changes.new(folder, title, person, day, priority, owner, due, labels, assignments)


def run_set(folder: str, arguments: Arguments) -> None:
    if len(arguments.positional) < 2:
        raise UsageError("too few arguments")
    numbers = read_id_list(arguments.positional[0])
    wanted = [read_change(text) for text in arguments.positional[1:]]
    person = read_name(arguments.required("--by"))
    day = read_date(arguments.required("--on"))
    changes.set_fields(folder, numbers, wanted, person, day)


def run_say(folder: str, arguments: Arguments) -> None:
    _expect_count(arguments, 2, 2)
    numbers = read_id_list(arguments.positional[0])
    text = read_text(arguments.positional[1])
    person = read_name(arguments.required("--by"))
    day = read_date(arguments.required("--on"))
    changes.say(folder, numbers, text, person, day)


def run_show(folder: str, arguments: Arguments) -> None:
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
    """The issues of the condition; the first thing a command does with the store."""
    condition.check(project)
    return [issue for issue in project.issues if condition.holds(issue, project)]


def _find_reported(project: Project, condition: Condition, arguments: Arguments) -> list[Issue]:
    """The issues of a report, which leaves out archived ones without --all."""
    found = _find(project, condition)
    if "--all" in arguments.flags:
        return found
    return [issue for issue in found if not issue.archived]


def run_list(folder: str, arguments: Arguments) -> None:
    condition = _query_argument(arguments)
    keys = parse_sort_keys(arguments.optional("--sort", "id"))
    form = read_choice(arguments.optional("--format", "table"), ["table", "csv", "json"])
    project = load_project(folder)
    found = _find_reported(project, condition, arguments)
    check_sort_keys(project, keys)
    issues = sort_issues(project, found, keys)
    print("\n".join(list_issues(project, issues, form)))


def _require_groups(project: Project, name: str) -> None:
    """Only an own field with a list of words has groups."""
    if not project.has_field(name):
        raise Refused(f"unknown field {name}")
    if project.field(name).kind != WORDS:
        raise Refused(f"cannot group by {name}")


def run_board(folder: str, arguments: Arguments) -> None:
    condition = _query_argument(arguments)
    fields = ["status", "priority", "owner", "label"]
    field = arguments.optional("--by", "status")
    if field not in fields and not is_field_name(field):
        raise UsageError(f"cannot group by {field!r}")
    project = load_project(folder)
    found = _find_reported(project, condition, arguments)
    if field not in fields:
        _require_groups(project, field)
    print("\n".join(board(project, found, field)))


def run_agenda(folder: str, arguments: Arguments) -> None:
    condition = _query_argument(arguments)
    day = read_date(arguments.required("--on"))
    project = load_project(folder)
    print("\n".join(agenda(project, _find(project, condition), day)))


def _period(arguments: Arguments) -> tuple[str, str]:
    """The days of --from and --to, empty where the option is missing."""
    first_day = ""
    if "--from" in arguments.options:
        first_day = read_date(arguments.options["--from"])
    last_day = ""
    if "--to" in arguments.options:
        last_day = read_date(arguments.options["--to"])
    if first_day and last_day and first_day > last_day:
        raise UsageError("--from is later than --to")
    return (first_day, last_day)


def run_history(folder: str, arguments: Arguments) -> None:
    condition = _query_argument(arguments)
    person = ""
    if "--person" in arguments.options:
        person = read_name(arguments.options["--person"])
    first_day, last_day = _period(arguments)
    last = 0
    if "--last" in arguments.options:
        last = read_count(arguments.options["--last"])
    forms = ["text", "markdown", "json", "summary"]
    form = read_choice(arguments.optional("--format", "text"), forms)
    project = load_project(folder)
    found = _find_reported(project, condition, arguments)
    if person and person not in project.people:
        raise Refused(f"unknown person {person}")
    entries = journal.entries(found)
    kept = journal.keep(entries, person, first_day, last_day, last)
    print("\n".join(show_history(project, kept, form)))


def run_work(folder: str, arguments: Arguments) -> None:
    _expect_count(arguments, 2, 3)
    number = read_id(arguments.positional[0])
    time = read_time(arguments.positional[1])
    note = ""
    if len(arguments.positional) == 3:
        note = read_text(arguments.positional[2])
    person = read_name(arguments.required("--by"))
    day = read_date(arguments.required("--on"))
    changes.work(folder, number, time, note, person, day)


def run_hours(folder: str, arguments: Arguments) -> None:
    condition = _query_argument(arguments)
    groups = ["person", "issue", "label", "month"]
    by = read_choice(arguments.optional("--by", "person"), groups)
    first_day, last_day = _period(arguments)
    form = read_choice(arguments.optional("--format", "table"), ["table", "csv"])
    project = load_project(folder)
    entries = journal.entries(_find_reported(project, condition, arguments))
    kept = journal.keep(entries, "", first_day, last_day, 0)
    worked = [entry for entry in kept if minutes_of_event(entry.event.text)]
    print("\n".join(show_hours(project, worked, by, form)))


def run_archive(folder: str, arguments: Arguments) -> None:
    _expect_count(arguments, 0, 0)
    before = read_date(arguments.required("--before"))
    archive.archive(folder, before, "--dry-run" in arguments.flags)


def run_restore(folder: str, arguments: Arguments) -> None:
    _expect_count(arguments, 1, 1)
    archive.restore(folder, read_id_list(arguments.positional[0]))
