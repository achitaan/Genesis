"""The text of project files and issue files.

The parse functions raise ValueError unless the text has exactly the form in
which it would be written.
"""

import re

from model import Event, Issue, Project
from values import (
    join_list, parse_date, parse_labels, parse_needs, parse_owner, parse_priority,
    parse_status, parse_text, parse_unique_words, parse_word,
)

PROJECT_FIELDS = {
    "name": (parse_text, str),
    "people": (parse_unique_words, join_list),
    "labels": (parse_unique_words, join_list),
}

ISSUE_FIELDS = {
    "title": (parse_text, str),
    "status": (parse_status, str),
    "priority": (parse_priority, str),
    "owner": (parse_owner, str),
    "labels": (parse_labels, join_list),
    "needs": (parse_needs, join_list),
}

EVENT = re.compile(r"([^ ]+) ([^ ]+): (.+)", re.DOTALL)


def _field_line(name, text):
    return f"{name}: {text}" if text else f"{name}:"


def _field_lines(item, fields):
    return [
        _field_line(name, write(getattr(item, name)))
        for name, (_, write) in fields.items()
    ]


def _parse_fields(lines, fields):
    """Returns the values of the lines, which must be one for each field."""
    if len(lines) != len(fields):
        raise ValueError("wrong number of lines")
    values = {}
    for line, (name, (parse, write)) in zip(lines, fields.items()):
        value = parse(line.removeprefix(f"{name}:").removeprefix(" "))
        if line != _field_line(name, write(value)):
            raise ValueError(f"wrong form: {line!r}")
        values[name] = value
    return values


def _split_lines(text):
    return text.removesuffix("\n").split("\n")


def project_text(project):
    return "\n".join(_field_lines(project, PROJECT_FIELDS)) + "\n"


def parse_project(text):
    project = Project(**_parse_fields(_split_lines(text), PROJECT_FIELDS))
    if not project.people:
        raise ValueError("a project without people")
    return project


def issue_text(issue):
    events = [f"{event.day} {event.person}: {event.text}" for event in issue.events]
    return "\n".join([*_field_lines(issue, ISSUE_FIELDS), "", *events]) + "\n"


def parse_issue(number, text):
    lines = _split_lines(text)
    count = len(ISSUE_FIELDS)
    values = _parse_fields(lines[:count], ISSUE_FIELDS)
    if lines[count:count + 1] != [""]:
        raise ValueError("no empty line after the fields")
    events = [_parse_event(line) for line in lines[count + 1:]]
    days = [event.day for event in events]
    if not events or days != sorted(days):
        raise ValueError("no events, or events in a wrong order")
    return Issue(number, **values, events=events)


def _parse_event(line):
    match = EVENT.fullmatch(line)
    if not match:
        raise ValueError(f"not an event: {line!r}")
    day, person, text = match.groups()
    if parse_text(text) != text:
        raise ValueError(f"wrong white space: {line!r}")
    return Event(parse_date(day), parse_word(person), text)
