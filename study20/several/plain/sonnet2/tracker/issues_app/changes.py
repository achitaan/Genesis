"""The commands that change the store, with the rules they enforce."""
import copy

from . import values
from .errors import Refused
from .model import Event, Issue, Project


def init(store, name, people, labels):
    if store.has_project():
        raise Refused(f"{store.directory} has a project")
    store.save_project(Project(name, people, labels))
    print(f"started {name}")


def new(store, title, by, on, priority, owner, labels):
    tracker = store.load()
    _check_person(tracker, by)
    if owner:
        _check_person(tracker, owner)
    _check_labels(tracker, labels)
    number = len(tracker.issues) + 1
    store.save_issue(Issue(number, title, priority=priority, owner=owner,
                           labels=labels, events=[Event(on, by, "opened")]))
    print(f"added #{number}")


def say(store, number, text, by, on):
    tracker = store.load()
    issue = _issue_to_change(tracker, number, by, on)
    issue.events.append(Event(on, by, f"says {text}"))
    store.save_issue(issue)
    print(f"#{number} noted")


def set_fields(store, number, changes, by, on):
    """changes is a list of (field, value), applied from left to right."""
    tracker = store.load()
    # A copy, so that the graph seen by the rules stays the stored one.
    issue = copy.deepcopy(_issue_to_change(tracker, number, by, on))
    events = []
    for name, value in changes:
        old = getattr(issue, name)
        if old == value:
            continue
        if name != "status" and issue.closed:
            raise Refused(f"#{number} is {issue.status}")
        _RULES[name](tracker, issue, value)
        setattr(issue, name, value)
        events.append(Event(on, by, f"{name} {_written(old)} -> {_written(value)}"))
    if not events:
        print("no change")
        return
    issue.events.extend(events)
    store.save_issue(issue)
    for event in events:
        print(f"#{number} {event.text}")


def _written(value):
    text = values.join(value) if isinstance(value, list) else str(value)
    return text or "none"


def find_issue(tracker, number):
    if number not in tracker.issues:
        raise Refused(f"no issue {number}")
    return tracker.issues[number]


def _issue_to_change(tracker, number, by, on):
    issue = find_issue(tracker, number)
    _check_person(tracker, by)
    if on < issue.updated:
        raise Refused(f"#{number} was changed on {issue.updated}")
    return issue


def _check_person(tracker, person):
    if person not in tracker.project.people:
        raise Refused(f"unknown person {person}")


def _check_labels(tracker, labels):
    for label in labels:
        if label not in tracker.project.labels:
            raise Refused(f"unknown label {label}")


def _any_value(tracker, issue, value):
    pass


def _owner_rule(tracker, issue, owner):
    if owner:
        _check_person(tracker, owner)


def _labels_rule(tracker, issue, labels):
    _check_labels(tracker, labels)


_TRANSITIONS = {
    "open": ("active", "dropped"),
    "active": ("open", "done", "dropped"),
    "done": ("open",),
    "dropped": ("open",),
}


def _status_rule(tracker, issue, status):
    if status not in _TRANSITIONS[issue.status]:
        raise Refused(f"#{issue.id} cannot go from {issue.status} to {status}")
    if status == "done":
        waiting = [f"#{n}" for n in issue.needs
                   if n in tracker.issues and not tracker.issues[n].closed]
        if waiting:
            raise Refused(f"#{issue.id} waits for {values.join(waiting)}")


def _needs_rule(tracker, issue, needs):
    for number in needs:
        find_issue(tracker, number)
    if any(tracker.reaches(number, issue.id) for number in needs):
        raise Refused(f"#{issue.id} would need itself")


_RULES = {
    "title": _any_value,
    "priority": _any_value,
    "owner": _owner_rule,
    "labels": _labels_rule,
    "status": _status_rule,
    "needs": _needs_rule,
}

FIELD_PARSERS = {
    "title": values.parse_text,
    "priority": values.parse_priority,
    "owner": values.parse_owner,
    "labels": values.parse_labels,
    "status": values.parse_status,
    "needs": values.parse_ids,
}
