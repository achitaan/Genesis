"""The commands that change issues, the project or the archive."""

from commandline import Request
from errors import Refusal
from project.edits import own_value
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
from project.store import Store
from project.values import DONE, OPEN
from project.worktime import format_time, work_event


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


def run_archive(store: Store, request: Request) -> str:
    ripe: list[Issue] = []
    for issue in store.issues:
        if issue.is_closed() and not issue.archived and issue.updated() < request.day:
            if not store.needed_by_open(issue):
                ripe.append(issue)
    if not ripe:
        return "nothing to archive\n"
    numbers = ", ".join([f"#{issue.number}" for issue in ripe])
    if "--dry-run" in request.flags:
        return f"would archive {numbers}\n"
    store.archive(ripe)
    return f"archived {numbers}\n"


def run_restore(store: Store, numbers: list[int]) -> str:
    issues: list[Issue] = []
    for number in numbers:
        issue = store.issue(number)
        if not issue.archived:
            raise Refusal(f"#{number} is not archived")
        issues.append(issue)
    store.restore(issues)
    return "".join([f"#{issue.number} restored\n" for issue in issues])
