"""Sorting of issues."""
from model.custom import FieldDef
from model.issue import Issue
from model.values import STATUSES

KEYS = ["id", "title", "status", "priority", "owner", "created", "updated", "due", "worked"]


class SortKey:
    def __init__(self, name: str, descending: bool):
        self.name = name
        self.descending = descending


def key_value(issue: Issue, name: str, fields: dict[str, FieldDef]) -> tuple:
    """A value whose order is the order of the issues under this key."""
    if name == "id":
        return (issue.number,)
    if name == "title":
        return (issue.title.lower(),)
    if name == "status":
        return (STATUSES.index(issue.status),)
    if name == "priority":
        return (issue.priority,)
    if name == "owner":
        return (issue.owner,)
    if name == "created":
        return (issue.created(),)
    if name == "updated":
        return (issue.updated(),)
    if name == "worked":
        return (issue.minutes(),)
    # What is left may have no value; such issues come after all others.
    if name == "due":
        return (0, issue.due) if issue.due != "" else (1,)
    if name not in issue.values:
        return (1,)
    return (0, fields[name].rank(issue.values[name]))


def sort_issues(issues: list[Issue], keys: list[SortKey],
                fields: list[FieldDef]) -> list[Issue]:
    """Stable sorts from the last key to the first; ties stay by id."""
    by_name = {definition.name: definition for definition in fields}
    result = sorted(issues, key=lambda issue: issue.number)
    for position in range(len(keys) - 1, -1, -1):
        name = keys[position].name
        result = sorted(result, key=lambda issue: key_value(issue, name, by_name),
                        reverse=keys[position].descending)
    return result
