"""Issues, projects and the text of their files."""
from model.dates import is_date
from model.values import (DEFAULT_STEPS, is_id, is_name, is_priority, is_step_list,
                          normalize_text, unique_ids, unique_names)
from model.own_fields import OwnField, fits, is_field_name, is_kind, kind_text, make_field
from model.times import time_minutes


class FormError(Exception):
    """A file does not have the form of section 3."""


class Project:
    def __init__(self, name: str, people: list[str], labels: list[str]):
        self.name = name
        self.people = people
        self.labels = labels
        self.fields: list[OwnField] = []
        self.steps: list[str] = DEFAULT_STEPS

    def statuses(self) -> list[str]:
        """All statuses in their order."""
        return ["open"] + self.steps + ["done", "dropped"]

    def find_field(self, name: str) -> int:
        """The place of the own field with this name, or -1."""
        for position in range(len(self.fields)):
            if self.fields[position].name == name:
                return position
        return -1


class Event:
    def __init__(self, day: str, person: str, text: str):
        self.day = day
        self.person = person
        self.text = text

    def minutes(self) -> int:
        """The time of an event with work, else 0."""
        if not self.text.startswith("worked "):
            return 0
        time = self.text[7:]
        colon = time.find(": ")
        if colon >= 0:
            time = time[:colon]
        return time_minutes(time)


class Issue:
    def __init__(self, number: int, title: str):
        self.number = number
        self.title = title
        self.status = "open"
        self.priority = 3
        self.owner = ""
        self.due = ""
        self.labels: list[str] = []
        self.needs: list[int] = []
        # Values of the own fields; a field without a value has no entry.
        self.extra: dict[str, str] = {}
        self.events: list[Event] = []
        # Whether its file stands in DIR/archive.
        self.archived = False

    def created(self) -> str:
        return self.events[0].day

    def updated(self) -> str:
        return self.events[-1].day

    def worked(self) -> int:
        """The time spent on the issue, in minutes."""
        total = 0
        for event in self.events:
            total += event.minutes()
        return total

    def closed(self) -> bool:
        return self.status == "done" or self.status == "dropped"

    def own_value(self, name: str) -> str:
        return self.extra.get(name, "")


def join_ids(ids: list[int]) -> str:
    return ", ".join([str(number) for number in ids])


def with_value(head: str, value: str) -> str:
    """A line of a file; nothing follows the colon of an empty value."""
    if value == "":
        return head + ":\n"
    return head + ": " + value + "\n"


def project_text(project: Project) -> str:
    text = (with_value("name", project.name)
            + with_value("people", ", ".join(project.people))
            + with_value("labels", ", ".join(project.labels)))
    if project.steps != DEFAULT_STEPS:
        text += with_value("steps", ", ".join(project.steps))
    for own in project.fields:
        text += with_value("field " + own.name, kind_text(own))
    return text


def issue_text(issue: Issue, project: Project) -> str:
    text = (with_value("title", issue.title)
            + with_value("status", issue.status)
            + with_value("priority", str(issue.priority))
            + with_value("owner", issue.owner))
    if issue.due != "":
        text += with_value("due", issue.due)
    text += (with_value("labels", ", ".join(issue.labels))
             + with_value("needs", join_ids(issue.needs)))
    for own in project.fields:
        value = issue.own_value(own.name)
        if value != "":
            text += with_value(own.name, value)
    text += "\n"
    for event in issue.events:
        text += event.day + " " + event.person + ": " + event.text + "\n"
    return text


def file_lines(text: str) -> list[str]:
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def field(line: str, head: str) -> str:
    """The value of a line `head: value` or `head:`."""
    if line == head + ":":
        return ""
    start = head + ": "
    if not line.startswith(start) or len(line) == len(start):
        raise FormError("expected " + head)
    return line[len(start):]


def list_field(line: str, head: str) -> list[str]:
    value = field(line, head)
    if value == "":
        return []
    return value.split(", ")


def is_text(value: str) -> bool:
    return value != "" and value == normalize_text(value)


def check_names(names: list[str]) -> None:
    for name in names:
        if not is_name(name):
            raise FormError("bad name")


def parse_project(text: str) -> Project:
    lines = file_lines(text)
    if len(lines) < 3:
        raise FormError("three lines expected")
    name = field(lines[0], "name")
    people = list_field(lines[1], "people")
    labels = list_field(lines[2], "labels")
    check_names(people)
    check_names(labels)
    if not is_text(name) or len(people) == 0:
        raise FormError("bad project")
    if len(set(people)) != len(people) or len(set(labels)) != len(labels):
        raise FormError("named twice")
    project = Project(name, people, labels)
    first_field = 3
    if len(lines) > 3 and lines[3].startswith("steps:"):
        project.steps = list_field(lines[3], "steps")
        if not is_step_list(project.steps) or project.steps == DEFAULT_STEPS:
            raise FormError("bad steps")
        first_field = 4
    for line in lines[first_field:]:
        own = parse_field_line(line)
        if project.find_field(own.name) >= 0:
            raise FormError("field twice")
        project.fields.append(own)
    return project


def parse_field_line(line: str) -> OwnField:
    """A line `field NAME: KIND`."""
    colon = line.find(": ")
    if not line.startswith("field ") or colon < 0:
        raise FormError("bad field")
    name = line[6:colon]
    parts = line[colon + 2:].split(", ")
    if not is_field_name(name) or not is_kind(parts):
        raise FormError("bad field")
    return make_field(name, parts)


def parse_event(line: str) -> Event:
    colon = line.find(": ")
    if colon < 0:
        raise FormError("bad event")
    head = line[:colon].split(" ")
    text = line[colon + 2:]
    if len(head) != 2 or not is_date(head[0]) or not is_name(head[1]) or text == "":
        raise FormError("bad event")
    event = Event(head[0], head[1], text)
    if text.startswith("worked "):
        colon = text.find(": ")
        if event.minutes() < 0 or (colon >= 0 and not is_text(text[colon + 2:])):
            raise FormError("bad work")
    return event


def take_own_values(issue: Issue, lines: list[str], project: Project) -> None:
    """Reads and removes the lines of the own fields, after the line needs."""
    for own in project.fields:
        if len(lines) > 6 and lines[6].startswith(own.name + ":"):
            value = field(lines[6], own.name)
            if not fits(own, value):
                raise FormError("bad value")
            issue.extra[own.name] = value
            del lines[6]


def parse_issue(number: int, text: str, project: Project) -> Issue:
    lines = file_lines(text)
    due = ""
    if len(lines) > 4 and lines[4].startswith("due:"):
        due = field(lines[4], "due")
        if not is_date(due):
            raise FormError("bad due date")
        del lines[4]
    if len(lines) < 8:
        raise FormError("bad issue")
    issue = Issue(number, field(lines[0], "title"))
    take_own_values(issue, lines, project)
    if len(lines) < 8 or lines[6] != "":
        raise FormError("bad issue")
    issue.status = field(lines[1], "status")
    priority = field(lines[2], "priority")
    issue.owner = field(lines[3], "owner")
    issue.due = due
    labels = list_field(lines[4], "labels")
    needs = list_field(lines[5], "needs")
    check_names(labels)
    for part in needs:
        if not is_id(part):
            raise FormError("bad number")
    if not is_text(issue.title) or issue.status not in project.statuses():
        raise FormError("bad title or status")
    if not is_priority(priority) or (issue.owner != "" and not is_name(issue.owner)):
        raise FormError("bad priority or owner")
    issue.priority = int(priority)
    issue.labels = unique_names(labels)
    issue.needs = unique_ids([int(part) for part in needs])
    previous = ""
    for line in lines[7:]:
        event = parse_event(line)
        if event.day < previous:
            raise FormError("events out of order")
        previous = event.day
        issue.events.append(event)
    return issue
