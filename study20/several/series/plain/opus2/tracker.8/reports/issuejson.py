"""Issues as JSON, for `show` and `list`."""

from project.files import Project
from project.issue import Issue
from project.ownfields import NUMBER, OwnField
from reports.jsontext import json_list, json_object, json_string


def issue_members(project: Project, issue: Issue) -> list[tuple[str, str]]:
    return [
        ("id", str(issue.number)),
        ("title", json_string(issue.title)),
        ("status", json_string(issue.status)),
        ("priority", issue.priority),
        ("owner", json_string(issue.owner)),
        ("due", json_string(issue.due)),
        ("labels", json_list([json_string(label) for label in issue.labels])),
        ("needs", json_list([str(number) for number in issue.needs])),
        ("created", json_string(issue.created())),
        ("updated", json_string(issue.updated())),
        ("minutes", str(issue.worked())),
    ] + [(field.name, own_value(issue, field)) for field in project.own_fields]


def own_value(issue: Issue, field: OwnField) -> str:
    value = issue.field(field.name)
    return value if field.kind.name == NUMBER and value != "" else json_string(value)


def issue_as_json(project: Project, issue: Issue) -> str:
    """The issue with its events."""
    events: list[str] = []
    for event in issue.events:
        events.append(json_object([
            ("day", json_string(event.day)),
            ("person", json_string(event.person)),
            ("text", json_string(event.text)),
        ]))
    return json_object(issue_members(project, issue) + [("events", json_list(events))]) + "\n"


def issues_as_json(project: Project, issues: list[Issue]) -> str:
    return json_list([json_object(issue_members(project, issue)) for issue in issues]) + "\n"
