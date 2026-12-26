"""Issues as JSON, for `show` and `list`."""

from project.issue import Issue
from reports.jsontext import json_list, json_object, json_string


def issue_members(issue: Issue) -> list[tuple[str, str]]:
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
    ]


def issue_as_json(issue: Issue) -> str:
    """The issue with its events."""
    events: list[str] = []
    for event in issue.events:
        events.append(json_object([
            ("day", json_string(event.day)),
            ("person", json_string(event.person)),
            ("text", json_string(event.text)),
        ]))
    return json_object(issue_members(issue) + [("events", json_list(events))]) + "\n"


def issues_as_json(issues: list[Issue]) -> str:
    return json_list([json_object(issue_members(issue)) for issue in issues]) + "\n"
