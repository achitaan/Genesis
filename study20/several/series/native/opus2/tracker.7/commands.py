"""Carries out the commands, except for batch."""

from commandline import Request, parse_command_line
from errors import Refusal, StoreError, UsageError
from project.edits import own_value
from project.files import Project
from project.issue import Event, Issue
from project.ownfields import OwnField
from project.rules import (
    apply_edit,
    change_field,
    issue_to_change,
    require_due,
    require_labels,
    require_person,
    require_time_left,
)
from project.store import Store, create_store, read_store
from project.values import DONE, OPEN
from project.worktime import format_time, work_event
from queries.sorting import check_sort_keys, sort_issues
from reports.agenda import agenda_report
from reports.board import board_report, check_grouping
from reports.entries import collect_entries
from reports.history import history_report
from reports.hours import hours_report
from reports.listing import list_report
from reports.show import show_report


class Result:
    """What a run gives: stdout, the exit status, and text for stderr."""

    def __init__(self, output: str, status: int, complaint: str) -> None:
        self.output = output
        self.status = status
        self.complaint = complaint


def run_words(words: list[str]) -> Result:
    """Runs one command line from its words."""
    try:
        return Result(run(parse_command_line(words)), 0, "")
    except UsageError as error:
        return Result("", 2, "tracker: " + error.message + "\n")
    except StoreError as error:
        return Result(error.message + "\n", 3, "")
    except Refusal as error:
        return Result("refused: " + error.reason + "\n", 4, "")


def run(request: Request) -> str:
    if request.command == "init":
        create_store(request.folder, Project(request.text, request.people, request.labels))
        return f"started {request.text}\n"
    store = read_store(request.folder)
    if request.command == "steps":
        return run_steps(store, request.steps)
    if request.command == "field":
        return run_field(store, request.field)
    if request.command == "new":
        return run_new(store, request)
    if request.command == "set":
        return run_set(store, request)
    if request.command == "say":
        return run_say(store, request)
    if request.command == "work":
        return run_work(store, request)
    if request.command == "show":
        return show_report(store, store.issue(request.numbers[0]), request.format)
    request.query.check(store.project)
    found = [issue for issue in store.issues if request.query.matches(issue, store)]
    if request.command == "history":
        if request.events.person != "":
            require_person(store.project, request.events.person)
        entries = collect_entries(found, request.events)
        return history_report(store.project, entries, request.format)
    if request.command == "hours":
        entries = collect_entries(found, request.events)
        return hours_report(store.project, entries, request.grouping, request.format)
    if request.command == "agenda":
        return agenda_report(store, found, request.day)
    if request.command == "board":
        check_grouping(store.project, request.grouping)
        return board_report(store, found, request.grouping)
    check_sort_keys(store.project, request.sort_keys)
    ordered = sort_issues(store.project, found, request.sort_keys)
    return list_report(store.project, ordered, request.format)


def run_steps(store: Store, steps: list[str]) -> str:
    project = store.project
    if project.steps == steps:
        return "no change\n"
    project.steps = steps
    for issue in store.issues:
        if issue.status not in project.statuses():
            raise Refusal(f"#{issue.number} is {issue.status}")
    store.save_project()
    return "steps " + " -> ".join([OPEN] + steps + [DONE]) + "\n"


def run_field(store: Store, field: OwnField) -> str:
    if store.project.own_field(field.name) is not None:
        raise Refusal(f"field {field.name} exists")
    store.project.fields.append(field)
    store.save_project()
    return f"added field {field.name}\n"


def run_new(store: Store, request: Request) -> str:
    require_person(store.project, request.person)
    if request.owner != "":
        require_person(store.project, request.owner)
    require_labels(store.project, request.labels)
    require_due(request.due, request.day)
    issue = Issue(len(store.issues) + 1, request.text)
    issue.priority = request.priority
    issue.owner = request.owner
    issue.due = request.due
    issue.labels = request.labels
    for edit in request.edits:
        issue.set_field(edit.field, own_value(store.project, edit))
    issue.events.append(Event(request.day, request.person, "opened"))
    store.save(issue)
    return f"added #{issue.number}\n"


def run_say(store: Store, request: Request) -> str:
    changed: list[Issue] = []
    lines: list[str] = []
    for number in request.numbers:
        issue = issue_to_change(store, number, request.person, request.day)
        issue.events.append(Event(request.day, request.person, "says " + request.text))
        changed.append(issue)
        lines.append(f"#{number} noted\n")
    store.save_all(changed)
    return "".join(lines)


def run_work(store: Store, request: Request) -> str:
    issue = issue_to_change(store, request.numbers[0], request.person, request.day)
    require_time_left(store, request.person, request.day, request.minutes)
    begun = ""
    if issue.status == OPEN:
        first = store.project.steps[0]
        change_field(issue, "status", first, request.person, request.day)
        begun = f"#{issue.number} {issue.events[-1].text}\n"
    text = work_event(request.minutes, request.text)
    issue.events.append(Event(request.day, request.person, text))
    store.save(issue)
    time = format_time(request.minutes)
    return begun + f"#{issue.number} worked {time}, {format_time(issue.minutes())} in all\n"


def run_set(store: Store, request: Request) -> str:
    changed: list[Issue] = []
    lines: list[str] = []
    for number in request.numbers:
        issue = issue_to_change(store, number, request.person, request.day)
        old_count = len(issue.events)
        for edit in request.edits:
            apply_edit(store, issue, edit, request.person, request.day)
        for event in issue.events[old_count:]:
            lines.append(f"#{number} {event.text}\n")
        if len(issue.events) > old_count:
            changed.append(issue)
    if not lines:
        return "no change\n"
    store.save_all(changed)
    return "".join(lines)
