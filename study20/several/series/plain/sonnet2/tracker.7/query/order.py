"""Sorting of issues."""
from model.issue import Issue, Project

KEYS = ["id", "title", "status", "priority", "owner", "created", "updated", "due", "worked"]


class SortKey:
    def __init__(self, name: str, descending: bool):
        self.name = name
        self.descending = descending


def key_value(issue: Issue, name: str, project: Project) -> tuple:
    """A value whose order is the order of the issues under this key."""
    if name == "id":
        return (issue.number,)
    if name == "title":
        return (issue.title.lower(),)
    if name == "status":
        return (project.statuses().index(issue.status),)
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
    definition = project.find_field(name)
    assert definition is not None
    return (0, definition.rank(issue.values[name]))


def sort_issues(issues: list[Issue], keys: list[SortKey],
                project: Project) -> list[Issue]:
    """Stable sorts from the last key to the first; ties stay by id."""
    result = sorted(issues, key=lambda issue: issue.number)
    for position in range(len(keys) - 1, -1, -1):
        name = keys[position].name
        result = sorted(result, key=lambda issue: key_value(issue, name, project),
                        reverse=keys[position].descending)
    return result
