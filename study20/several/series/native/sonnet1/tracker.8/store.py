"""Reads and writes the folder of a project."""

import os

from dates import is_date
from errors import StoreError
from fields import SIMPLE_KINDS, WORDS, OwnField, are_words, is_field_name
from forms import PRIORITIES, is_id, is_name, normalize
from model import Event, Issue, Project, join_numbers
from workflow import DEFAULT_STEPS, is_step_list
from worktime import WORKED, minutes_of_event

PROJECT_FILE = "project.txt"
ARCHIVE_FOLDER = "archive"
LINES_OF_A_PROJECT = 3  # without the lines of steps and own fields
FIELD_START = "field "
LINES_BEFORE_EVENTS = 7  # without the line of a due date


class _BrokenFile(Exception):
    """The text of a file does not have the right form."""


def _project_path(folder: str) -> str:
    return f"{folder}/{PROJECT_FILE}"


def _issue_path(folder: str, number: int, archived: bool) -> str:
    place = f"{folder}/{ARCHIVE_FOLDER}" if archived else folder
    return f"{place}/{str(number).rjust(4, '0')}.txt"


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


def _parse_field(line: str) -> OwnField:
    """A line `field NAME: KIND`."""
    start, colon, kind = line.partition(": ")
    _require(colon != "" and start.startswith(FIELD_START))
    name = start[len(FIELD_START) :]
    _require(is_field_name(name))
    if kind in SIMPLE_KINDS:
        return OwnField(name, kind, [])
    words = kind.split(", ")
    _require(are_words(words))
    return OwnField(name, WORDS, words)


def _parse_project(lines: list[str]) -> Project:
    _require(len(lines) >= LINES_OF_A_PROJECT)
    name = _text_field(lines[0], "name")
    people = _names_field(lines[1], "people")
    _require(len(people) > 0)
    labels = _names_field(lines[2], "labels")
    steps = DEFAULT_STEPS
    start = LINES_OF_A_PROJECT
    if len(lines) > start and lines[start].startswith("steps:"):
        steps = _names_field(lines[start], "steps")
        _require(is_step_list(steps) and steps != DEFAULT_STEPS)
        start += 1
    fields = [_parse_field(line) for line in lines[start:]]
    names = [field.name for field in fields]
    _require(len(set(names)) == len(names))
    return Project(name, people, labels, [], fields, steps)


def _parse_event(line: str) -> Event:
    """A line `DATE P: EVENT`."""
    start, colon, text = line.partition(": ")
    day, space, person = start.partition(" ")
    _require(colon != "" and space != "" and is_date(day) and is_name(person))
    _require(text != "" and text == normalize(text))
    _require(not text.startswith(WORKED) or minutes_of_event(text) > 0)
    return Event(day, person, text)


def _parse_issue(number: int, lines: list[str], project: Project) -> Issue:
    _require(len(lines) > LINES_BEFORE_EVENTS)
    title = _text_field(lines[0], "title")
    status = _field(lines[1], "status")
    _require(status in project.statuses())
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
    values: dict[str, str] = {}
    end = 2  # the index of the empty line
    for field in project.fields:
        start = f"{field.name}: "
        if end < len(rest) and rest[end].startswith(start):
            value = rest[end][len(start) :]
            _require(value != "" and field.tidied(value) == value)
            values[field.name] = value
            end += 1
    _require(end + 1 < len(rest) and rest[end] == "")
    events = [_parse_event(line) for line in rest[end + 1 :]]
    days = [event.day for event in events]
    _require(days == sorted(days))
    return Issue(number, title, status, int(priority), owner, due, labels, needs, events, values, False)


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
        while True:
            path = _issue_path(folder, number, False)
            archived = not os.path.exists(path)
            if archived:
                path = _issue_path(folder, number, True)
                if not os.path.exists(path):
                    break
            issue = _parse_issue(number, _read_lines(path), project)
            issue.archived = archived
            project.issues.append(issue)
            number += 1
    except _BrokenFile:
        raise StoreError(f"broken {path}")
    return project


def _field_line(name: str, value: str) -> str:
    return f"{name}: {value}" if value else f"{name}:"


def _write_lines(path: str, lines: list[str]) -> None:
    with open(path, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")


def save_project(folder: str, project: Project) -> None:
    """Makes the folder if needed and writes project.txt."""
    os.makedirs(folder, exist_ok=True)
    lines = [
        _field_line("name", project.name),
        _field_line("people", ", ".join(project.people)),
        _field_line("labels", ", ".join(project.labels)),
    ]
    if project.steps != DEFAULT_STEPS:
        lines.append(_field_line("steps", ", ".join(project.steps)))
    for field in project.fields:
        lines.append(_field_line(f"{FIELD_START}{field.name}", field.kind_text()))
    _write_lines(_project_path(folder), lines)


def save_issue(folder: str, project: Project, issue: Issue) -> None:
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
    ]
    for field in project.fields:
        if field.name in issue.values:
            lines.append(_field_line(field.name, issue.values[field.name]))
    lines.append("")
    for event in issue.events:
        lines.append(f"{event.day} {event.person}: {event.text}")
    _write_lines(_issue_path(folder, issue.number, issue.archived), lines)


def move_issue(folder: str, number: int, to_archive: bool) -> None:
    """Moves the file of an issue into the archive or back, as it is."""
    if to_archive:
        os.makedirs(f"{folder}/{ARCHIVE_FOLDER}", exist_ok=True)
    source = _issue_path(folder, number, not to_archive)
    os.rename(source, _issue_path(folder, number, to_archive))
