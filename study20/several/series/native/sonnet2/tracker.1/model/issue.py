"""Issues, projects and the text of their files."""
from model.dates import is_date
from model.values import (STATUSES, is_id, is_name, is_priority,
                          normalize_text, unique_ids, unique_names)


class FormError(Exception):
    """A file does not have the form of section 3."""


class Project:
    def __init__(self, name: str, people: list[str], labels: list[str]):
        self.name = name
        self.people = people
        self.labels = labels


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
        self.events: list[Event] = []

    def created(self) -> str:
        return self.events[0].day

    def updated(self) -> str:
        return self.events[-1].day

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
    return (with_value("name", project.name)
            + with_value("people", ", ".join(project.people))
            + with_value("labels", ", ".join(project.labels)))


def issue_text(issue: Issue) -> str:
    text = (with_value("title", issue.title)
            + with_value("status", issue.status)
            + with_value("priority", str(issue.priority))
            + with_value("owner", issue.owner))
    if issue.due != "":
        text += with_value("due", issue.due)
    text += (with_value("labels", ", ".join(issue.labels))
             + with_value("needs", join_ids(issue.needs))
             + "\n")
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
    if len(lines) != 3:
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
    return Project(name, people, labels)


def parse_event(line: str) -> Event:
    colon = line.find(": ")
    if colon < 0:
        raise FormError("bad event")
    head = line[:colon].split(" ")
    text = line[colon + 2:]
    if len(head) != 2 or not is_date(head[0]) or not is_name(head[1]) or text == "":
        raise FormError("bad event")
    return Event(head[0], head[1], text)


def parse_issue(number: int, text: str) -> Issue:
    lines = file_lines(text)
    due = ""
    if len(lines) > 4 and lines[4].startswith("due:"):
        due = field(lines[4], "due")
        if not is_date(due):
            raise FormError("bad due date")
        del lines[4]
    if len(lines) < 8 or lines[6] != "":
        raise FormError("bad issue")
    issue = Issue(number, field(lines[0], "title"))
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
    if not is_text(issue.title) or issue.status not in STATUSES:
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
