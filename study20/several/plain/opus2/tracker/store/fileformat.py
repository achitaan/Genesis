"""The form of the project file and the issue files.

A file is read leniently and then compared with what would be written for it, so a file
has the right form exactly if it would be written the same way.
"""

import re

from model.issue import Event, Issue
from model.project import Project
from values import (
    parse_date, parse_distinct_names, parse_name, parse_name_set, parse_number_set, parse_owner,
    parse_people, parse_priority, parse_status, parse_text, show_list,
)

PROJECT_FIELDS = {"name": parse_text, "people": parse_people, "labels": parse_distinct_names}
ISSUE_FIELDS = {
    "title": parse_text,
    "status": parse_status,
    "priority": parse_priority,
    "owner": parse_owner,
    "labels": parse_name_set,
    "needs": parse_number_set,
}

_EVENT = re.compile("([^ ]+) ([^ ]+): (.*)")


def parse_project(text):
    """The project (still without issues); ValueError if the form is wrong."""
    project = Project(**_parse_fields(_lines(text), PROJECT_FIELDS))
    _check_same(format_project(project), text)
    return project


def format_project(project):
    return _format_fields(project, PROJECT_FIELDS)


def parse_issue(number, text):
    """The issue; ValueError if the form is wrong."""
    lines = _lines(text)
    count = len(ISSUE_FIELDS)
    fields = _parse_fields(lines[:count], ISSUE_FIELDS)
    events = [_parse_event(line) for line in lines[count + 1:]]
    if not events or events != sorted(events, key=lambda event: event.day):
        raise ValueError("no events, or not the oldest first")
    issue = Issue(id=number, events=events, **fields)
    _check_same(format_issue(issue), text)
    return issue


def format_issue(issue):
    events = "".join(f"{event.day} {event.person}: {event.text}\n" for event in issue.events)
    return _format_fields(issue, ISSUE_FIELDS) + "\n" + events


def _lines(text):
    return text.removesuffix("\n").split("\n")


def _parse_fields(lines, fields):
    if len(lines) != len(fields):
        raise ValueError("wrong number of lines")
    return {name: parse(line.partition(":")[2].strip(" ")) for line, (name, parse) in zip(lines, fields.items())}


def _format_fields(record, fields):
    lines = []
    for name in fields:
        value = getattr(record, name)
        shown = show_list(value) if isinstance(value, list) else str(value)
        lines.append(f"{name}: {shown}\n" if shown else f"{name}:\n")
    return "".join(lines)


def _parse_event(line):
    match = _EVENT.fullmatch(line)
    if not match:
        raise ValueError("not an event")
    return Event(parse_date(match[1]), parse_name(match[2]), parse_text(match[3]))


def _check_same(written, text):
    # Only the newline of the last line may be missing.
    if written.removesuffix("\n") != text.removesuffix("\n"):
        raise ValueError("not in the standard form")
