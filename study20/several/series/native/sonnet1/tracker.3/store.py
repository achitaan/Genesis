"""Reads and writes the folder of a project."""

import os

from dates import is_date
from errors import StoreError
from forms import PRIORITIES, STATUSES, is_id, is_name, normalize
from model import Event, Issue, Project, join_numbers

PROJECT_FILE = "project.txt"
LINES_BEFORE_EVENTS = 7  # without the line of a due date


class _BrokenFile(Exception):
    """The text of a file does not have the right form."""


def _project_path(folder: str) -> str:
    return f"{folder}/{PROJECT_FILE}"


def _issue_path(folder: str, number: int) -> str:
    return f"{folder}/{str(number).rjust(4, '0')}.txt"


def _require(condition: bool) -> None:
    if not condition:
        raise _BrokenFile("wrong form")


def _read_lines(path: str) -> list[str]:
    with open(path, encoding="utf-8") as file:
        text = file.read()
    if text.endswith("\n"):
        text = text[:-1]
    return text.split("\n")


def _field(line: str, name: str) -> str:
    """The value of a line `NAME: VALUE`, empty for a line `NAME:`."""
    if line == f"{name}:":
        return ""
    start = f"{name}: "
    _require(line.startswith(start) and len(line) > len(start))
    return line[len(start) :]


def _text_field(line: str, name: str) -> str:
    value = _field(line, name)
    _require(value != "" and value == normalize(value))
    return value


def _names_field(line: str, name: str) -> list[str]:
    """A list of different people or labels."""
    value = _field(line, name)
    if not value:
        return []
    names = value.split(", ")
    _require(all(is_name(part) for part in names) and len(set(names)) == len(names))
    return names


def _numbers_field(line: str, name: str) -> list[int]:
    """A sorted list of different issue numbers."""
    value = _field(line, name)
    if not value:
        return []
    parts = value.split(", ")
    _require(all(is_id(part) for part in parts))
    numbers = [int(part) for part in parts]
    _require(numbers == sorted(set(numbers)))
    return numbers


def _parse_project(lines: list[str]) -> Project:
    _require(len(lines) == 3)
    name = _text_field(lines[0], "name")
    people = _names_field(lines[1], "people")
    _require(len(people) > 0)
    return Project(name, people, _names_field(lines[2], "labels"), [])


def _parse_event(line: str) -> Event:
    """A line `DATE P: EVENT`."""
    start, colon, text = line.partition(": ")
    day, space, person = start.partition(" ")
    _require(colon != "" and space != "" and is_date(day) and is_name(person))
    _require(text != "" and text == normalize(text))
    return Event(day, person, text)


def _parse_issue(number: int, lines: list[str]) -> Issue:
    _require(len(lines) > LINES_BEFORE_EVENTS)
    title = _text_field(lines[0], "title")
    status = _field(lines[1], "status")
    _require(status in STATUSES)
    priority = _field(lines[2], "priority")
    _require(priority in PRIORITIES)
    owner = _field(lines[3], "owner")
    _require(owner == "" or is_name(owner))
    due = ""
    rest = lines[4:]
    if rest[0].startswith("due:"):
        due = _field(rest[0], "due")
        _require(is_date(due))
        rest = rest[1:]
    _require(len(rest) > LINES_BEFORE_EVENTS - 4)
    labels = _names_field(rest[0], "labels")
    _require(labels == sorted(labels))
    needs = _numbers_field(rest[1], "needs")
    _require(rest[2] == "")
    events = [_parse_event(line) for line in rest[3:]]
    days = [event.day for event in events]
    _require(days == sorted(days))
    return Issue(number, title, status, int(priority), owner, due, labels, needs, events)


def project_exists(folder: str) -> bool:
    return os.path.exists(_project_path(folder))


def load_project(folder: str) -> Project:
    """Reads the whole store; raises StoreError if that is not possible."""
    if not project_exists(folder):
        raise StoreError(f"no project in {folder}")
    path = _project_path(folder)
    try:
        project = _parse_project(_read_lines(path))
        number = 1
        path = _issue_path(folder, number)
        while os.path.exists(path):
            project.issues.append(_parse_issue(number, _read_lines(path)))
            number += 1
            path = _issue_path(folder, number)
    except _BrokenFile:
        raise StoreError(f"broken {path}")
    return project


def _field_line(name: str, value: str) -> str:
    return f"{name}: {value}" if value else f"{name}:"


def _write_lines(path: str, lines: list[str]) -> None:
    with open(path, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")


def save_new_project(folder: str, project: Project) -> None:
    """Makes the folder if needed and writes project.txt."""
    os.makedirs(folder, exist_ok=True)
    lines = [
        _field_line("name", project.name),
        _field_line("people", ", ".join(project.people)),
        _field_line("labels", ", ".join(project.labels)),
    ]
    _write_lines(_project_path(folder), lines)


def save_issue(folder: str, issue: Issue) -> None:
    lines = [
        _field_line("title", issue.title),
        _field_line("status", issue.status),
        _field_line("priority", str(issue.priority)),
        _field_line("owner", issue.owner),
    ]
    if issue.due:
        lines.append(_field_line("due", issue.due))
    lines += [
        _field_line("labels", ", ".join(issue.labels)),
        _field_line("needs", join_numbers(issue.needs)),
        "",
    ]
    for event in issue.events:
        lines.append(f"{event.day} {event.person}: {event.text}")
    _write_lines(_issue_path(folder, issue.number), lines)
