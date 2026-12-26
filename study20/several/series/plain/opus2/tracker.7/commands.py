"""Carries out the commands, except for batch."""

from commandline import Request, parse_command_line
from errors import Refusal, StoreError, UsageError
from project.files import Project
from project.history import select_events
from project.issue import Event, Issue
from project.rules import (
    apply_edit,
    change_field,
    check_due,
    check_steps,
    check_work,
    issue_to_change,
    own_field_value,
    require_labels,
    require_person,
)
from project.statuses import DONE, OPEN
from project.store import Store, create_store, read_store
from project.worktime import format_time, work_event_text
from queries.sorting import check_sort_keys, sort_issues
from reports.agenda import agenda_report
from reports.board import board_report, check_grouping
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
    if request.command == "new":
        return run_new(store, request)
    if request.command == "set":
        return run_set(store, request)
    if request.command == "say":
        return run_say(store, request)
    if request.command == "work":
        return run_work(store, request)
    if request.command == "steps":
        return run_steps(store, request)
    if request.command == "field":
        return run_field(store, request)
    if request.command == "show":
        return show_report(store, store.issue(request.number), request.format)
    return run_report(store, request)


def run_report(store: Store, request: Request) -> str:
    """The commands that take a query."""
    project = store.project
    request.query.check(project)
    found = [issue for issue in store.issues if request.query.matches(issue, store)]
    if request.command == "board":
        check_grouping(project, request.grouping)
        return board_report(store, found, request.grouping)
    if request.command == "agenda":
        return agenda_report(store, found, request.day)
    if request.command == "history":
        if request.event_filter.person != "":
            require_person(project, request.event_filter.person)
        entries = select_events(found, request.event_filter)
        return history_report(project, entries, request.format)
    if request.command == "hours":
        entries = select_events(found, request.event_filter)
        return hours_report(project, entries, request.grouping, request.format)
    check_sort_keys(project, request.sort_keys)
    issues = sort_issues(project, found, request.sort_keys)
    return list_report(project, issues, request.format)


def run_new(store: Store, request: Request) -> str:
    require_person(store.project, request.person)
    if request.owner != "":
        require_person(store.project, request.owner)
    require_labels(store.project, request.labels)
    check_due(request.due, request.day)
    own_values = [(edit.field, own_field_value(store.project, edit)) for edit in request.edits]
    issue = Issue(len(store.issues) + 1, request.text)
    issue.priority = request.priority
    issue.owner = request.owner
    issue.due = request.due
    for name, value in own_values:
        issue.set_field(name, value)
    issue.labels = request.labels
    issue.events.append(Event(request.day, request.person, "opened"))
    store.save(issue)
    return f"added #{issue.number}\n"


def run_steps(store: Store, request: Request) -> str:
    if store.project.steps == request.steps:
        return "no change\n"
    check_steps(store, request.steps)
    store.project.steps = request.steps
    store.save_project()
    return "steps " + " -> ".join([OPEN] + request.steps + [DONE]) + "\n"


def run_field(store: Store, request: Request) -> str:
    field = request.own_field
    if store.project.own_field(field.name) is not None:
        raise Refusal(f"field {field.name} exists")
    store.project.own_fields.append(field)
    store.save_project()
    return f"added field {field.name}\n"


def run_say(store: Store, request: Request) -> str:
    issues: list[Issue] = []
    for number in request.numbers:
        issue = issue_to_change(store, number, request.person, request.day)
        issue.events.append(Event(request.day, request.person, "says " + request.text))
        issues.append(issue)
    store.save_all(issues)
    return "".join([f"#{issue.number} noted\n" for issue in issues])


def run_work(store: Store, request: Request) -> str:
    issue = issue_to_change(store, request.number, request.person, request.day)
    check_work(store, request.minutes, request.person, request.day)
    lines = ""
    if issue.status == OPEN:
        first_step = store.project.steps[0]
        change_field(issue, "status", first_step, request.person, request.day)
        lines = f"#{issue.number} {issue.events[-1].text}\n"
    text = work_event_text(request.minutes, request.text)
    issue.events.append(Event(request.day, request.person, text))
    store.save(issue)
    time = format_time(request.minutes)
    return lines + f"#{issue.number} worked {time}, {format_time(issue.worked())} in all\n"


def run_set(store: Store, request: Request) -> str:
    changed: list[Issue] = []
    lines: list[str] = []
    for number in request.numbers:
        issue = issue_to_change(store, number, request.person, request.day)
        old_count = len(issue.events)
        for edit in request.edits:
            apply_edit(store, issue, edit, request.person, request.day)
        new_events = issue.events[old_count:]
        if new_events:
            changed.append(issue)
            lines.extend([f"#{number} {event.text}\n" for event in new_events])
    store.save_all(changed)
    return "".join(lines) if lines else "no change\n"
