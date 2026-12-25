"""The commands that change the store: init, field, new, say, set and work."""
import os
import sys

from commands.checks import Refused, check_due, check_labels, check_person
from commands.fields import change_field, own_value, put_value
from model.issue import Event, Issue, Project
from model.dates import MINUTES_PER_DAY
from model.store import (Store, create_project, project_path, save_issue,
                         save_project)
from model.worktime import event_minutes, format_time, parse_time, work_event
from request import Request


def init(request: Request) -> int:
    if os.path.exists(project_path(request.store)):
        raise Refused(request.store + " has a project")
    project = Project(request.text, request.people, request.labels, [])
    create_project(request.store, project)
    sys.stdout.write("started " + request.text + "\n")
    return 0


def add_field(store: Store, request: Request) -> int:
    definition = request.definition
    if store.project.find_field(definition.name) is not None:
        raise Refused("field " + definition.name + " exists")
    store.project.fields.append(definition)
    save_project(store.folder, store.project)
    sys.stdout.write("added field " + definition.name + "\n")
    return 0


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
    for change in request.changes:
        definition, value = own_value(store, change)
        put_value(issue, definition.name, value)
    issue.events.append(Event(request.day, request.by, "opened"))
    save_issue(store, issue)
    sys.stdout.write("added #" + str(issue.number) + "\n")
    return 0


def existing_issue(store: Store, request: Request, number: int) -> Issue:
    """An issue of `say` and `set`, after the three reasons they share."""
    if not store.find(number):
        raise Refused("no issue " + str(number))
    check_person(store, request.by)
    issue = store.issue(number)
    if request.day < issue.updated():
        raise Refused("#" + str(issue.number) + " was changed on " + issue.updated())
    return issue


def say(store: Store, request: Request) -> int:
    issues: list[Issue] = []
    for number in request.numbers:
        issue = existing_issue(store, request, number)
        issue.events.append(Event(request.day, request.by, "says " + request.text))
        issues.append(issue)
    for issue in issues:
        save_issue(store, issue)
    for issue in issues:
        sys.stdout.write("#" + str(issue.number) + " noted\n")
    return 0


def minutes_on(store: Store, person: str, day: str) -> int:
    """The time of a person in all issues on one day."""
    return sum([event_minutes(event.text) or 0
                for issue in store.issues
                for event in issue.events
                if event.person == person and event.day == day])


def work(store: Store, request: Request) -> int:
    issue = existing_issue(store, request, request.number)
    if issue.status == "open":
        raise Refused("#" + str(issue.number) + " is open")
    minutes = parse_time(request.time) or 0
    if minutes_on(store, request.by, request.day) + minutes > MINUTES_PER_DAY:
        raise Refused(request.by + " has more than 24h on " + request.day)
    issue.events.append(Event(request.day, request.by,
                              work_event(request.time, request.text)))
    save_issue(store, issue)
    sys.stdout.write("#" + str(issue.number) + " worked " + request.time + ", "
                     + format_time(issue.minutes()) + " in all\n")
    return 0


def set_fields(store: Store, request: Request) -> int:
    """Changes are made in memory; nothing is written before all are allowed."""
    changed: list[Issue] = []
    lines: list[str] = []
    for number in request.numbers:
        issue = existing_issue(store, request, number)
        events: list[str] = []
        for change in request.changes:
            text = change_field(store, issue, change)
            if text != "":
                events.append(text)
                issue.events.append(Event(request.day, request.by, text))
        if len(events) > 0:
            changed.append(issue)
            lines += ["#" + str(number) + " " + text for text in events]
    for issue in changed:
        save_issue(store, issue)
    if len(lines) == 0:
        lines = ["no change"]
    for line in lines:
        sys.stdout.write(line + "\n")
    return 0
