"""The commands that change an existing store. Each returns its output."""

from commandline import Request
from errors import Refusal
from project.archive import issues_to_archive, issues_to_restore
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
from project.store import Store
from project.worktime import format_time, work_event_text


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


def run_archive(store: Store, request: Request) -> str:
    issues = issues_to_archive(store, request.day)
    if not issues:
        return "nothing to archive\n"
    numbers = ", ".join([f"#{issue.number}" for issue in issues])
    if request.dry_run:
        return f"would archive {numbers}\n"
    store.move_all(issues, True)
    return f"archived {numbers}\n"


def run_restore(store: Store, request: Request) -> str:
    issues = issues_to_restore(store, request.numbers)
    store.move_all(issues, False)
    return "".join([f"#{issue.number} restored\n" for issue in issues])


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
