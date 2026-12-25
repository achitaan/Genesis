"""The fields that `set` can change, and what each of them allows."""

from errors import Refused
from rules.checks import check_labels, check_person, find_issue
from values import (
    NOBODY, NONE, WHITE_SPACE, join_list, parse_labels, parse_needs, parse_owner,
    parse_priority, parse_status, parse_text,
)

NEXT_STATUSES = {
    "open": ("active", "dropped"),
    "active": ("open", "done", "dropped"),
    "done": ("open",),
    "dropped": ("open",),
}


def _allow_any(tracker, issue, value):
    """Every value is allowed."""


def _check_owner(tracker, issue, owner):
    if owner != NOBODY:
        check_person(tracker.project, owner)


def _check_labels(tracker, issue, labels):
    check_labels(tracker.project, labels)


def _check_status(tracker, issue, status):
    if status not in NEXT_STATUSES[issue.status]:
        raise Refused(f"#{issue.id} cannot go from {issue.status} to {status}")
    waits_for = tracker.open_needs(issue)
    if status == "done" and waits_for:
        numbers = ", ".join(f"#{number}" for number in waits_for)
        raise Refused(f"#{issue.id} waits for {numbers}")


def _check_needs(tracker, issue, needs):
    for number in needs:
        find_issue(tracker, number)
    if tracker.leads_to(needs, issue.id):
        raise Refused(f"#{issue.id} would need itself")


# For each field: how to read a value, how to write it, and what checks it.
FIELDS = {
    "title": (parse_text, str, _allow_any),
    "status": (parse_status, str, _check_status),
    "priority": (parse_priority, str, _allow_any),
    "owner": (parse_owner, str, _check_owner),
    "labels": (parse_labels, join_list, _check_labels),
    "needs": (parse_needs, join_list, _check_needs),
}


def parse_change(text):
    """Reads FIELD=VALUE; returns the field and the value."""
    field, equals, value = text.partition("=")
    if not equals or field not in FIELDS:
        raise ValueError(f"not a change of a field: {text!r}")
    return field, FIELDS[field][0](value.strip(WHITE_SPACE))


def apply_change(tracker, issue, field, value):
    """Changes the issue and returns the text of the event, or None."""
    _, write, check = FIELDS[field]
    old = getattr(issue, field)
    if value == old:
        return None
    if field != "status" and issue.is_closed:
        raise Refused(f"#{issue.id} is {issue.status}")
    check(tracker, issue, value)
    setattr(issue, field, value)
    return f"{field} {write(old) or NONE} -> {write(value) or NONE}"
