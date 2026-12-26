"""The form of the project file and the issue files."""

from project.issue import Event, Issue
from project.ownfields import OwnField, is_field_name, parse_kind
from project.statuses import CLOSED_STATUSES, DEFAULT_STEPS, OPEN, parse_steps
from project.values import (
    PRIORITIES,

    is_date,
    is_text,
    is_word,
    parse_ids,
    parse_words,
)
from project.worktime import is_work, parse_work

FIELDS = ["title", "status", "priority", "owner", "due", "labels", "needs"]
ALWAYS_WRITTEN = ["title", "status", "priority", "owner", "labels", "needs"]
STEPS_START = "steps:"
OWN_FIELD_START = "field "


class Project:
    def __init__(self, name: str, people: list[str], labels: list[str]) -> None:
        self.name = name
        self.people = people
        self.labels = labels
        self.steps = DEFAULT_STEPS
        self.own_fields: list[OwnField] = []

    def statuses(self) -> list[str]:
        """All statuses in their order."""
        return [OPEN] + self.steps + CLOSED_STATUSES

    def own_field(self, name: str) -> OwnField | None:
        for field in self.own_fields:
            if field.name == name:
                return field
        return None


def format_field(name: str, value: str) -> str:
    return name + ":" + (" " + value if value != "" else "") + "\n"


def format_project(project: Project) -> str:
    steps = ""
    if project.steps != DEFAULT_STEPS:
        steps = format_field("steps", ", ".join(project.steps))
    return (
        format_field("name", project.name)
        + format_field("people", ", ".join(project.people))
        + format_field("labels", ", ".join(project.labels))
        + steps
        + "".join([
            format_field(OWN_FIELD_START + field.name, field.kind.as_text())
            for field in project.own_fields
        ])
    )


def format_event(event: Event) -> str:
    return f"{event.day} {event.person}: {event.text}"


def format_issue(project: Project, issue: Issue) -> str:
    fields: list[str] = []
    for name in FIELDS + [field.name for field in project.own_fields]:
        value = issue.field(name)
        if value != "" or name in ALWAYS_WRITTEN:
            fields.append(format_field(name, value))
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
    more_lines = without_last_end(lines[3:])
    if more_lines and more_lines[0].startswith(STEPS_START):
        steps = parse_steps(field_value(more_lines.pop(0)))
        if steps is None:
            return None
        project.steps = steps
    if not add_own_fields(project, more_lines):
        return None
    return project if has_form(content, format_project(project)) else None


def add_own_fields(project: Project, lines: list[str]) -> bool:
    """Reads the lines that define fields; False if one is wrong."""
    for line in lines:
        name = line[len(OWN_FIELD_START):].split(":")[0]
        kind = parse_kind(field_value(line))
        if not is_field_name(name) or kind is None or project.own_field(name) is not None:
            return False
        project.own_fields.append(OwnField(name, kind))
    return True


def without_last_end(lines: list[str]) -> list[str]:
    """Drops the empty text that splitting gives after the end of the last line."""
    return lines[:-1] if lines and lines[-1] == "" else lines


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
    if lines[4].startswith("due:"):
        issue.due = field_value(lines.pop(4))
        if not is_date(issue.due) or len(lines) < 8:
            return None
    labels = parse_words(field_value(lines[4]))
    needs = parse_ids(field_value(lines[5]))
    if labels is None or needs is None:
        return None
    issue.labels = sorted(set(labels))
    issue.needs = needs
    if not is_text(issue.title) or issue.status not in project.statuses():
        return None
    if issue.priority not in PRIORITIES:
        return None
    if issue.owner != "" and not is_word(issue.owner):
        return None
    if "" not in lines[6:]:
        return None
    end_of_fields = lines.index("", 6)
    if not add_own_values(project, issue, lines[6:end_of_fields]):
        return None
    if not add_events(issue, without_last_end(lines[end_of_fields + 1:])):
        return None
    return issue if has_form(content, format_issue(project, issue)) else None


def add_own_values(project: Project, issue: Issue, lines: list[str]) -> bool:
    """Reads the lines of the project's own fields; False if one is wrong."""
    for line in lines:
        name = line.split(":")[0]
        field = project.own_field(name)
        if field is None or not field.kind.accepts(field_value(line)):
            return False
        issue.set_field(name, field_value(line))
    return True


def add_events(issue: Issue, lines: list[str]) -> bool:
    """Reads the lines of the events; False if one is wrong."""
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
    if is_work(text) and parse_work(text) is None:
        return None
    return Event(day, person, text)
