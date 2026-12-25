"""Changing the fields of an issue."""

from dataclasses import dataclass
from typing import Callable

from errors import Refused
from model.issue import Event
from rules.checks import require_issue, require_labels, require_person
from textio import WHITE_SPACE
from values import (
    ACTIVE, DONE, DROPPED, NOBODY, NONE, OPEN, parse_name_set, parse_number_set, parse_owner,
    parse_priority, parse_status, parse_text, show_ids, show_list,
)

NEXT_STATUSES = {
    OPEN: (ACTIVE, DROPPED),
    ACTIVE: (OPEN, DONE, DROPPED),
    DONE: (OPEN,),
    DROPPED: (OPEN,),
}


def _always_allowed(project, issue, value):
    pass


def _check_owner(project, issue, owner):
    if owner != NOBODY:
        require_person(project, owner)


def _check_labels(project, issue, labels):
    require_labels(project, labels)


def _check_status(project, issue, status):
    if status not in NEXT_STATUSES[issue.status]:
        raise Refused(f"#{issue.id} cannot go from {issue.status} to {status}")
    waiting_for = project.open_needs(issue)
    if status == DONE and waiting_for:
        raise Refused(f"#{issue.id} waits for {show_ids(waiting_for)}")


def _check_needs(project, issue, needs):
    for number in needs:
        require_issue(project, number)
    if any(project.depends_on(number, issue.id) for number in needs):
        raise Refused(f"#{issue.id} would need itself")


@dataclass(frozen=True)
class Field:
    parse: Callable  # from the text of a VALUE; ValueError if it has the wrong form
    check: Callable  # raises Refused if (project, issue, value) is not allowed


FIELDS = {
    "title": Field(parse_text, _always_allowed),
    "priority": Field(parse_priority, _always_allowed),
    "owner": Field(parse_owner, _check_owner),
    "labels": Field(parse_name_set, _check_labels),
    "status": Field(parse_status, _check_status),
    "needs": Field(parse_number_set, _check_needs),
}


def parse_change(text):
    """The field and the value of `FIELD=VALUE`; ValueError if the form is wrong."""
    name, equals, value = text.partition("=")
    if not equals or name not in FIELDS:
        raise ValueError(f"{text!r} is not FIELD=VALUE")
    return name, FIELDS[name].parse(value.strip(WHITE_SPACE))


def change_field(project, issue, name, value, person, day):
    """Set a field and return the event for it, or None if it has the value already."""
    old = getattr(issue, name)
    if value == old:
        return None
    if name != "status" and issue.is_closed:
        raise Refused(f"#{issue.id} is {issue.status}")
    FIELDS[name].check(project, issue, value)
    setattr(issue, name, value)
    event = Event(day, person, f"{name} {_show(old)} -> {_show(value)}")
    issue.events.append(event)
    return event


def _show(value):
    text = show_list(value) if isinstance(value, list) else str(value)
    return text or NONE
