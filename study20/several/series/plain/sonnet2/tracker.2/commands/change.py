"""The commands that change the store: init, new, say and set."""
import os
import sys

from model.issue import Event, Issue, Project, join_ids
from model.store import Store, create_project, project_path, save_issue
from request import Change, Request


class Refused(Exception):
    """A rule forbids the command."""


def init(request: Request) -> int:
    if os.path.exists(project_path(request.store)):
        raise Refused(request.store + " has a project")
    project = Project(request.text, request.people, request.labels)
    create_project(request.store, project)
    sys.stdout.write("started " + request.text + "\n")
    return 0


def check_person(store: Store, person: str) -> None:
    if person not in store.project.people:
        raise Refused("unknown person " + person)


def check_labels(store: Store, labels: list[str]) -> None:
    for label in labels:
        if label not in store.project.labels:
            raise Refused("unknown label " + label)


def check_due(due: str, created: str) -> None:
    if due != "" and due < created:
        raise Refused("due " + due + " is before " + created)


def new(store: Store, request: Request) -> int:
    check_person(store, request.by)
    if request.owner != "":
        check_person(store, request.owner)
    check_labels(store, request.labels)
    check_due(request.due, request.day)
    issue = Issue(len(store.issues) + 1, request.text)
    issue.priority = request.priority
    issue.owner = request.owner
    issue.due = request.due
    issue.labels = request.labels
    issue.events.append(Event(request.day, request.by, "opened"))
    save_issue(store.folder, issue)
    sys.stdout.write("added #" + str(issue.number) + "\n")
    return 0


def existing_issue(store: Store, request: Request) -> Issue:
    """The issue of `say` and `set`, after the three reasons they share."""
    if not store.find(request.number):
        raise Refused("no issue " + str(request.number))
    check_person(store, request.by)
    issue = store.issue(request.number)
    if request.day < issue.updated():
        raise Refused("#" + str(issue.number) + " was changed on " + issue.updated())
    return issue


def say(store: Store, request: Request) -> int:
    issue = existing_issue(store, request)
    issue.events.append(Event(request.day, request.by, "says " + request.text))
    save_issue(store.folder, issue)
    sys.stdout.write("#" + str(issue.number) + " noted\n")
    return 0


def shown(value: str) -> str:
    return value if value != "" else "none"


def current_value(issue: Issue, field: str) -> str:
    if field == "title":
        return issue.title
    if field == "status":
        return issue.status
    if field == "priority":
        return str(issue.priority)
    if field == "owner":
        return issue.owner
    if field == "due":
        return issue.due
    if field == "labels":
        return ", ".join(issue.labels)
    return join_ids(issue.needs)


def wanted_value(change: Change) -> str:
    if change.field == "labels":
        return ", ".join(change.names)
    if change.field == "needs":
        return join_ids(change.ids)
    return change.text


def depends_on(store: Store, start: int, target: int) -> bool:
    """Whether start is target or needs it, directly or through others."""
    seen: set[int] = set()
    waiting: list[int] = [start]
    while len(waiting) > 0:
        number = waiting.pop()
        if number == target:
            return True
        if number in seen or not store.find(number):
            continue
        seen.add(number)
        for needed in store.issue(number).needs:
            waiting.append(needed)
    return False


def check_status(store: Store, issue: Issue, wanted: str) -> None:
    name = "#" + str(issue.number)
    old = issue.status
    if old == "open":
        possible = wanted == "active" or wanted == "dropped"
    elif old == "active":
        possible = wanted != "active"
    else:
        possible = wanted == "open"
    if not possible:
        raise Refused(name + " cannot go from " + old + " to " + wanted)
    if wanted == "done":
        waits: list[str] = []
        for number in issue.needs:
            if store.find(number) and not store.issue(number).closed():
                waits.append("#" + str(number))
        if len(waits) > 0:
            raise Refused(name + " waits for " + ", ".join(waits))


def apply_change(store: Store, issue: Issue, change: Change) -> None:
    """Checks the reasons of the field and sets it."""
    field = change.field
    if field == "title":
        issue.title = change.text
    elif field == "priority":
        issue.priority = int(change.text)
    elif field == "owner":
        if change.text != "":
            check_person(store, change.text)
        issue.owner = change.text
    elif field == "labels":
        check_labels(store, change.names)
        issue.labels = change.names
    elif field == "due":
        check_due(change.text, issue.created())
        issue.due = change.text
    elif field == "status":
        check_status(store, issue, change.text)
        issue.status = change.text
    else:
        for number in change.ids:
            if not store.find(number):
                raise Refused("no issue " + str(number))
        for number in change.ids:
            if depends_on(store, number, issue.number):
                raise Refused("#" + str(issue.number) + " would need itself")
        issue.needs = change.ids


def set_fields(store: Store, request: Request) -> int:
    issue = existing_issue(store, request)
    events: list[str] = []
    for change in request.changes:
        old = current_value(issue, change.field)
        new_value = wanted_value(change)
        if old == new_value:
            continue
        if change.field != "status" and issue.closed():
            raise Refused("#" + str(issue.number) + " is " + issue.status)
        apply_change(store, issue, change)
        text = change.field + " " + shown(old) + " -> " + shown(new_value)
        events.append(text)
        issue.events.append(Event(request.day, request.by, text))
    if len(events) == 0:
        sys.stdout.write("no change\n")
        return 0
    save_issue(store.folder, issue)
    for text in events:
        sys.stdout.write("#" + str(issue.number) + " " + text + "\n")
    return 0
