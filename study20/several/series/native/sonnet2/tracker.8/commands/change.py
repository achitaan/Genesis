"""The commands that change the store: init, new, say and set."""
import os
import sys

from request import Request
from commands.fields import (apply_change, current_value, full_change,
                             own_change, shown, wanted_value)
from commands.rules import Refused, check_due, check_labels, check_person
from model.issue import Event, Issue, Project
from model.store import Store, create_project, project_path, save_issue


def init(request: Request) -> int:
    if os.path.exists(project_path(request.store)):
        raise Refused(request.store + " has a project")
    project = Project(request.text, request.people, request.labels)
    create_project(request.store, project)
    sys.stdout.write("started " + request.text + "\n")
    return 0


def new(store: Store, request: Request) -> int:
    check_person(store, request.by)
    if request.owner != "":
        check_person(store, request.owner)
    check_labels(store, request.labels)
    check_due(request.due, request.day)
    values = [own_change(store, change) for change in request.changes]
    issue = Issue(len(store.issues) + 1, request.text)
    issue.priority = request.priority
    issue.owner = request.owner
    issue.due = request.due
    issue.labels = request.labels
    for value in values:
        if value.text != "":
            issue.extra[value.field] = value.text
        elif value.field in issue.extra:
            del issue.extra[value.field]
    issue.events.append(Event(request.day, request.by, "opened"))
    save_issue(store, issue)
    sys.stdout.write("added #" + str(issue.number) + "\n")
    return 0


def existing_issue(store: Store, request: Request, number: int) -> Issue:
    """The issue of `say` and `set`, after the three reasons they share."""
    if not store.find(number):
        raise Refused("no issue " + str(number))
    if store.issue(number).archived:
        raise Refused("#" + str(number) + " is archived")
    check_person(store, request.by)
    issue = store.issue(number)
    if request.day < issue.updated():
        raise Refused("#" + str(issue.number) + " was changed on " + issue.updated())
    return issue


def say(store: Store, request: Request) -> int:
    noted: list[Issue] = []
    for number in request.numbers:
        issue = existing_issue(store, request, number)
        issue.events.append(Event(request.day, request.by, "says " + request.text))
        noted.append(issue)
    for issue in noted:
        save_issue(store, issue)
    for issue in noted:
        sys.stdout.write("#" + str(issue.number) + " noted\n")
    return 0


def change_issue(store: Store, request: Request, issue: Issue) -> list[str]:
    """Makes the changes of `set` in one issue; gives the texts of the events."""
    events: list[str] = []
    for change in request.changes:
        full = full_change(store, issue, change)
        old = current_value(issue, full.field)
        new_value = wanted_value(full)
        if old == new_value:
            continue
        if full.field != "status" and issue.closed():
            raise Refused("#" + str(issue.number) + " is " + issue.status)
        apply_change(store, issue, full, request.by)
        text = full.field + " " + shown(old) + " -> " + shown(new_value)
        events.append(text)
        issue.events.append(Event(request.day, request.by, text))
    return events


def set_fields(store: Store, request: Request) -> int:
    changed: list[Issue] = []
    lines = ""
    for number in request.numbers:
        issue = existing_issue(store, request, number)
        events = change_issue(store, request, issue)
        if len(events) > 0:
            changed.append(issue)
        for text in events:
            lines += "#" + str(issue.number) + " " + text + "\n"
    for issue in changed:
        save_issue(store, issue)
    sys.stdout.write(lines if lines != "" else "no change\n")
    return 0
