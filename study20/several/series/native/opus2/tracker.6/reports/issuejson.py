"""Issues as JSON, for `show` and `list`."""

from project.files import Project
from project.issue import Issue
from project.ownfields import NUMBER
from reports.jsontext import json_list, json_object, json_string


def issue_members(project: Project, issue: Issue) -> list[tuple[str, str]]:
    members = [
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
        ("minutes", str(issue.minutes())),
    ]
    for field in project.fields:
        value = issue.field(field.name)
        if field.kind != NUMBER or value == "":
            value = json_string(value)
        members.append((field.name, value))
    return members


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
