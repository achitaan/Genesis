"""An issue as a JSON object."""

from custom import CustomField
from model import Event, Issue, Project
from reports.jsontext import json_list, json_object, json_text


def _own_value(issue: Issue, field: CustomField) -> str:
    value = issue.custom.get(field.name, "")
    return value if value and field.kind == "number" else json_text(value)


def _members(project: Project, issue: Issue) -> list[tuple[str, str]]:
    """The members that `show` and `list` have in common."""
    return [
        ("id", str(issue.number)),
        ("title", json_text(issue.title)),
        ("status", json_text(issue.status)),
        ("priority", str(issue.priority)),
        ("owner", json_text(issue.owner)),
        ("due", json_text(issue.due)),
        ("labels", json_list([json_text(label) for label in issue.labels])),
        ("needs", json_list([str(number) for number in issue.needs])),
        ("created", json_text(issue.created())),
        ("updated", json_text(issue.updated())),
        ("minutes", str(issue.minutes())),
    ] + [(field.name, _own_value(issue, field)) for field in project.fields]


def _event_json(event: Event) -> str:
    return json_object(
        [
            ("day", json_text(event.day)),
            ("person", json_text(event.person)),
            ("text", json_text(event.text)),
        ]
    )


def issue_with_events(project: Project, issue: Issue) -> str:
    events = json_list([_event_json(event) for event in issue.events])
    return json_object(_members(project, issue) + [("events", events)])


def issue_without_events(project: Project, issue: Issue) -> str:
    return json_object(_members(project, issue))
