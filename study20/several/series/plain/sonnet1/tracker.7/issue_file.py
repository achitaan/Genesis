"""The form of the file of an issue."""

from custom import CustomField
from fileform import field_line, field_value, require, text_value
from forms import PRIORITIES, is_date, is_id, is_name, normalize
from model import Event, Issue, Project, join_numbers


def _labels_value(line: str) -> list[str]:
    """A sorted list of different labels."""
    value = field_value(line, "labels")
    if not value:
        return []
    labels = value.split(", ")
    require(all(is_name(part) for part in labels) and labels == sorted(set(labels)))
    return labels


def _needs_value(line: str) -> list[int]:
    """A sorted list of different issue numbers."""
    value = field_value(line, "needs")
    if not value:
        return []
    parts = value.split(", ")
    require(all(is_id(part) for part in parts))
    numbers = [int(part) for part in parts]
    require(numbers == sorted(set(numbers)))
    return numbers


def _own_values(lines: list[str], fields: list[CustomField]) -> dict[str, str]:
    """The lines of the own fields that have a value, in the project's order."""
    values: dict[str, str] = {}
    position = 0
    for field in fields:
        if position < len(lines) and lines[position].startswith(f"{field.name}:"):
            value = field_value(lines[position], field.name)
            require(value != "" and field.fit(value) == value)
            values[field.name] = value
            position += 1
    require(position == len(lines))
    return values


def _parse_event(line: str) -> Event:
    """A line `DATE P: EVENT`."""
    start, colon, text = line.partition(": ")
    day, space, person = start.partition(" ")
    require(colon != "" and space != "" and is_date(day) and is_name(person))
    require(text != "" and text == normalize(text))
    event = Event(day, person, text)
    require(event.minutes() is not None)
    return event


def parse_issue(number: int, lines: list[str], project: Project) -> Issue:
    require("" in lines)
    end = lines.index("")
    head, history = lines[:end], lines[end + 1 :]
    due = ""
    if len(head) > 4 and head[4].startswith("due:"):
        due = field_value(head[4], "due")
        require(is_date(due))
        head = head[:4] + head[5:]
    require(len(head) >= 6 and len(history) > 0)
    title = text_value(head[0], "title")
    status = field_value(head[1], "status")
    require(status in project.statuses())
    priority = field_value(head[2], "priority")
    require(priority in PRIORITIES)
    owner = field_value(head[3], "owner")
    require(owner == "" or is_name(owner))
    labels = _labels_value(head[4])
    needs = _needs_value(head[5])
    custom = _own_values(head[6:], project.fields)
    events = [_parse_event(line) for line in history]
    days = [event.day for event in events]
    require(days == sorted(days))
    return Issue(
        number, title, status, int(priority), owner, labels, needs, events, due, custom
    )


def issue_lines(issue: Issue, fields: list[CustomField]) -> list[str]:
    lines = [
        field_line("title", issue.title),
        field_line("status", issue.status),
        field_line("priority", str(issue.priority)),
        field_line("owner", issue.owner),
    ]
    if issue.due:
        lines.append(field_line("due", issue.due))
    lines.append(field_line("labels", ", ".join(issue.labels)))
    lines.append(field_line("needs", join_numbers(issue.needs)))
    for field in fields:
        if field.name in issue.custom:
            lines.append(field_line(field.name, issue.custom[field.name]))
    lines.append("")
    for event in issue.events:
        lines.append(f"{event.day} {event.person}: {event.text}")
    return lines
