"""Sorting of issues."""
from model.issue import Issue, Project
from model.own_fields import rank
from model.values import STATUSES

KEYS = ["id", "title", "status", "priority", "owner", "created", "updated", "due", "worked"]


class SortKey:
    def __init__(self, name: str, descending: bool):
        self.name = name
        self.descending = descending


def own_key_text(issue: Issue, name: str, project: Project) -> str:
    """Issues without a value come after all others."""
    own = project.fields[project.find_field(name)]
    value = issue.own_value(name)
    if value == "":
        return "1"
    if own.kind == "text":
        return "0" + value.lower()
    return "0" + str(rank(own, value)).rjust(8, "0")


def key_text(issue: Issue, name: str, project: Project) -> str:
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
    if name == "worked":
        return str(issue.worked()).rjust(10, "0")
    if name == "updated":
        return issue.updated()
    return own_key_text(issue, name, project)


def sort_issues(issues: list[Issue], keys: list[SortKey],
                project: Project) -> list[Issue]:
    """Stable sorts from the last key to the first; ties stay by id."""
    result = sorted(issues, key=lambda issue: issue.number)
    for position in range(len(keys) - 1, -1, -1):
        name = keys[position].name
        result = sorted(result, key=lambda issue: key_text(issue, name, project),
                        reverse=keys[position].descending)
    return result
