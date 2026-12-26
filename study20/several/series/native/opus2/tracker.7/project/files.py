"""The form of the project file and the issue files."""

from errors import Refusal
from project.dates import is_date
from project.issue import Event, Issue
from project.ownfields import OwnField, parse_own_field
from project.values import (
    DONE,
    DROPPED,
    OPEN,
    PRIORITIES,
    is_text,
    is_word,
    parse_ids,
    parse_words,
)
from project.worktime import WORK_START

FIELDS = ["title", "status", "priority", "owner", "due", "labels", "needs"]
DEFAULT_STEPS = ["active"]
OPTIONAL_FIELDS = ["due"]  # their lines are left out if they are empty


class Project:
    def __init__(self, name: str, people: list[str], labels: list[str]) -> None:
        self.name = name
        self.people = people
        self.labels = labels
        self.steps = DEFAULT_STEPS  # the statuses between open and done
        self.fields: list[OwnField] = []

    def statuses(self) -> list[str]:
        return [OPEN] + self.steps + [DONE, DROPPED]

    def require_status(self, status: str) -> None:
        if status not in self.statuses():
            raise Refusal("unknown status " + status)

    def own_field(self, name: str) -> OwnField | None:
        for field in self.fields:
            if field.name == name:
                return field
        return None

    def required_field(self, name: str) -> OwnField:
        field = self.own_field(name)
        if field is None:
            raise Refusal("unknown field " + name)
        return field


def format_field(name: str, value: str) -> str:
    return name + ":" + (" " + value if value != "" else "") + "\n"


def format_project(project: Project) -> str:
    lines = [
        format_field("name", project.name),
        format_field("people", ", ".join(project.people)),
        format_field("labels", ", ".join(project.labels)),
    ]
    if project.steps != DEFAULT_STEPS:
        lines.append(format_field("steps", ", ".join(project.steps)))
    for field in project.fields:
        lines.append(format_field("field " + field.name, field.kind_text()))
    return "".join(lines)


def format_event(event: Event) -> str:
    return f"{event.day} {event.person}: {event.text}"


def format_issue(project: Project, issue: Issue) -> str:
    fields: list[str] = []
    for name in FIELDS:
        value = issue.field(name)
        if value != "" or name not in OPTIONAL_FIELDS:
            fields.append(format_field(name, value))
    for field in project.fields:
        value = issue.field(field.name)
        if value != "":
            fields.append(format_field(field.name, value))
    events = [format_event(event) + "\n" for event in issue.events]
    return "".join(fields) + "\n" + "".join(events)


def field_value(line: str) -> str:
    """What follows the name of a field."""
    return line[line.find(":") + 1:].strip()


def has_form(content: str, expected: str) -> bool:
    """Whether a file is written exactly as expected.

    Only the end of the last line may be missing.
    """
    return content == expected or content + "\n" == expected


def parse_project(content: str) -> Project | None:
    """The project of a file, or None if the file is broken."""
    lines = content.split("\n")
    if len(lines) < 3:
        return None
    name = field_value(lines[0])
    people = parse_words(field_value(lines[1]))
    labels = parse_words(field_value(lines[2]))
    if not is_text(name) or people is None or labels is None or not people:
        return None
    if len(set(people)) != len(people) or len(set(labels)) != len(labels):
        return None
    project = Project(name, people, labels)
    position = 3
    if len(lines) > position and lines[position].startswith("steps:"):
        steps = parse_steps(field_value(lines[position]))
        if steps is None:
            return None
        project.steps = steps
        position += 1
    for line in lines[position:]:
        if line != "" and not add_own_field(project, line):
            return None
    return project if has_form(content, format_project(project)) else None


def parse_steps(text: str) -> list[str] | None:
    """The steps of a list in their order; None if the list is wrong."""
    steps = parse_words(text)
    if steps is None or not steps or len(set(steps)) != len(steps):
        return None
    for step in steps:
        if step in [OPEN, DONE, DROPPED]:
            return None
    return steps


def add_own_field(project: Project, line: str) -> bool:
    """Reads a line that defines a field; False if it is wrong."""
    colon = line.find(":")
    if colon < 0 or not line.startswith("field "):
        return False
    name = line[len("field "):colon]
    field = parse_own_field(name, field_value(line))
    if field is None or project.own_field(name) is not None:
        return False
    project.fields.append(field)
    return True


def parse_issue(project: Project, number: int, content: str) -> Issue | None:
    """The issue of a file, or None if the file is broken.

    The values are read tolerantly; a file that does not look the same when
    it is written again did not have the right form.
    """
    lines = content.split("\n")
    if len(lines) < 8:
        return None
    issue = Issue(number, field_value(lines[0]))
    issue.status = field_value(lines[1])
    issue.priority = field_value(lines[2])
    issue.owner = field_value(lines[3])
    position = 4
    if lines[position].startswith("due:"):
        issue.due = field_value(lines[position])
        if not is_date(issue.due):
            return None
        position += 1
    labels = parse_words(field_value(lines[position]))
    needs = parse_ids(field_value(lines[position + 1]))
    if labels is None or needs is None:
        return None
    issue.labels = sorted(set(labels))
    issue.needs = needs
    if not is_text(issue.title) or issue.priority not in PRIORITIES:
        return None
    if issue.status not in project.statuses():
        return None
    if issue.owner != "" and not is_word(issue.owner):
        return None
    position += 2
    while position < len(lines) and lines[position] != "":
        if not add_own_value(project, issue, lines[position]):
            return None
        position += 1
    if not add_events(issue, lines[position + 1:]):
        return None
    return issue if has_form(content, format_issue(project, issue)) else None


def add_own_value(project: Project, issue: Issue, line: str) -> bool:
    """Reads the line of a field of the project; False if it is wrong."""
    field = project.own_field(line[:max(line.find(":"), 0)])
    value = field_value(line)
    if field is None or value == "" or not field.allows(value):
        return False
    issue.set_field(field.name, field.tidied(value))
    return True


def add_events(issue: Issue, lines: list[str]) -> bool:
    """Reads the lines of the events; False if one is wrong."""
    if lines and lines[-1] == "":
        lines = lines[:-1]
    for line in lines:
        event = parse_event(line)
        if event is None or (issue.events and event.day < issue.updated()):
            return False
        issue.events.append(event)
    return len(issue.events) > 0


def parse_event(line: str) -> Event | None:
    day = line[:10]
    colon = line.find(":")
    if colon < 0:
        return None
    person = line[11:colon]
    text = line[colon + 2:]
    if not is_date(day) or not is_word(person) or not is_text(text):
        return None
    event = Event(day, person, text)
    if text.startswith(WORK_START) and event.minutes() == 0:
        return None
    return event
