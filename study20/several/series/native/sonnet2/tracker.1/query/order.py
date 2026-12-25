"""Sorting of issues."""
from model.issue import Issue
from model.values import STATUSES

KEYS = ["id", "title", "status", "priority", "owner", "created", "updated", "due"]


class SortKey:
    def __init__(self, name: str, descending: bool):
        self.name = name
        self.descending = descending


def key_text(issue: Issue, name: str) -> str:
    """A text whose order is the order of the issues under this key."""
    if name == "id":
        return str(issue.number).rjust(6, "0")
    if name == "title":
        return issue.title.lower()
    if name == "status":
        return str(STATUSES.index(issue.status))
    if name == "priority":
        return str(issue.priority)
    if name == "owner":
        return issue.owner
    if name == "created":
        return issue.created()
    if name == "due":
        return issue.due if issue.due != "" else "none"
    return issue.updated()


def sort_issues(issues: list[Issue], keys: list[SortKey]) -> list[Issue]:
    """Stable sorts from the last key to the first; ties stay by id."""
    result = sorted(issues, key=lambda issue: issue.number)
    for position in range(len(keys) - 1, -1, -1):
        name = keys[position].name
        result = sorted(result, key=lambda issue: key_text(issue, name),
                        reverse=keys[position].descending)
    return result
