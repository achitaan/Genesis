"""Issues, projects and the text of their files."""
from model.custom import FieldDef, define_field, is_field_name
from model.values import (DEFAULT_STEPS, are_steps, is_date, is_id, is_name, is_priority,
                          normalize_text, unique_ids, unique_names)
from model.worktime import WORKED, event_minutes, parse_time


class FormError(Exception):
    """A file does not have the form of section 3."""


class Project:
    def __init__(self, name: str, people: list[str], labels: list[str],
                 fields: list[FieldDef], steps: list[str]):
        self.name = name
        self.people = people
        self.labels = labels
        self.fields = fields
        self.steps = steps

    def statuses(self) -> list[str]:
        """All statuses, in their order."""
        return ["open"] + self.steps + ["done", "dropped"]

    def find_field(self, name: str) -> FieldDef | None:
        for definition in self.fields:
            if definition.name == name:
                return definition
        return None


class Event:
    def __init__(self, day: str, person: str, text: str):
        self.day = day
        self.person = person
        self.text = text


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
        self.values: dict[str, str] = {}
        self.events: list[Event] = []
        # Where the file stands; not a part of its contents.
        self.archived = False

    def created(self) -> str:
        return self.events[0].day

    def updated(self) -> str:
        return self.events[-1].day

    def minutes(self) -> int:
        """The time of all events with work."""
        return sum([event_minutes(event.text) or 0 for event in self.events])

    def closed(self) -> bool:
        return self.status == "done" or self.status == "dropped"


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
    for definition in project.fields:
        text += with_value("field " + definition.name, definition.kind_text())
    return text


def issue_text(issue: Issue, fields: list[FieldDef]) -> str:
    text = (with_value("title", issue.title)
            + with_value("status", issue.status)
            + with_value("priority", str(issue.priority))
            + with_value("owner", issue.owner)
            + (with_value("due", issue.due) if issue.due != "" else "")
            + with_value("labels", ", ".join(issue.labels))
            + with_value("needs", join_ids(issue.needs)))
    for definition in fields:
        if definition.name in issue.values:
            text += with_value(definition.name, issue.values[definition.name])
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


def parse_field(line: str) -> FieldDef:
    name, colon, kind = line.partition(": ")
    if not name.startswith("field ") or not colon:
        raise FormError("field expected")
    name = name[len("field "):]
    definition = define_field(name, kind.split(", "))
    if not is_field_name(name) or definition is None:
        raise FormError("bad field")
    return definition


def parse_project(text: str) -> Project:
    lines = file_lines(text)
    if len(lines) < 3:
        raise FormError("three lines expected")
    name = field(lines[0], "name")
    people = list_field(lines[1], "people")
    labels = list_field(lines[2], "labels")
    steps = DEFAULT_STEPS
    first_field = 3
    if len(lines) > 3 and lines[3].startswith("steps:"):
        steps = list_field(lines[3], "steps")
        if not are_steps(steps) or steps == DEFAULT_STEPS:
            raise FormError("bad steps")
        first_field = 4
    fields = [parse_field(line) for line in lines[first_field:]]
    check_names(people)
    check_names(labels)
    if not is_text(name) or len(people) == 0:
        raise FormError("bad project")
    if len(set(people)) != len(people) or len(set(labels)) != len(labels):
        raise FormError("named twice")
    if len(set([definition.name for definition in fields])) != len(fields):
        raise FormError("field named twice")
    return Project(name, people, labels, fields, steps)


def check_work(rest: str) -> None:
    """What follows `worked `: a TIME, perhaps with `: TEXT`."""
    time, colon, note = rest.partition(": ")
    if parse_time(time) is None or (colon != "" and not is_text(note)):
        raise FormError("bad work")


def parse_event(line: str) -> Event:
    colon = line.find(": ")
    if colon < 0:
        raise FormError("bad event")
    head = line[:colon].split(" ")
    text = line[colon + 2:]
    if len(head) != 2 or not is_date(head[0]) or not is_name(head[1]) or text == "":
        raise FormError("bad event")
    if text.startswith(WORKED):
        check_work(text[len(WORKED):])
    return Event(head[0], head[1], text)


def parse_values(lines: list[str], fields: list[FieldDef]) -> dict[str, str]:
    """The lines of the own fields, which must be in the order of the project."""
    values: dict[str, str] = {}
    position = 0
    for definition in fields:
        if position < len(lines) and lines[position].startswith(definition.name + ":"):
            value = field(lines[position], definition.name)
            if value == "" or not definition.fits(value):
                raise FormError("bad value")
            values[definition.name] = value
            position += 1
    if position != len(lines):
        raise FormError("unexpected line")
    return values


def parse_issue(number: int, text: str, project: Project) -> Issue:
    lines = file_lines(text)
    due = ""
    if len(lines) > 4 and lines[4].startswith("due:"):
        due = field(lines.pop(4), "due")
        if not is_date(due):
            raise FormError("bad due date")
    if "" not in lines:
        raise FormError("bad issue")
    end = lines.index("")
    if end < 6 or len(lines) < end + 2:
        raise FormError("bad issue")
    issue = Issue(number, field(lines[0], "title"))
    issue.due = due
    issue.values = parse_values(lines[6:end], project.fields)
    issue.status = field(lines[1], "status")
    priority = field(lines[2], "priority")
    issue.owner = field(lines[3], "owner")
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
    for line in lines[end + 1:]:
        event = parse_event(line)
        if event.day < previous:
            raise FormError("events out of order")
        previous = event.day
        issue.events.append(event)
    return issue
