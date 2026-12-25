"""Sorts issues by the keys of --sort."""

from dataclasses import dataclass

from custom import is_field_name
from errors import Refused, UsageError
from forms import split_list
from model import Issue, Project

SORT_FIELDS = ["id", "title", "status", "priority", "owner", "created", "updated", "due", "worked"]
DESCENDING = ":desc"


@dataclass
class SortKey:
    field: str
    descending: bool


def parse_sort_keys(text: str) -> list[SortKey]:
    keys: list[SortKey] = []
    for part in split_list(text):
        descending = part.endswith(DESCENDING)
        field = part[: -len(DESCENDING)] if descending else part
        if field not in SORT_FIELDS and not is_field_name(field):
            raise UsageError(f"cannot sort by {part!r}")
        keys.append(SortKey(field, descending))
    return keys


def check_sort_keys(project: Project, keys: list[SortKey]) -> None:
    """Refuses a key that names a field the project does not have."""
    for key in keys:
        if key.field not in SORT_FIELDS and project.own_field(key.field) is None:
            raise Refused(f"unknown field {key.field}")


def _own_rank(project: Project, issue: Issue, name: str) -> tuple[int, int | str]:
    value = issue.custom.get(name, "")
    if not value:
        return (1, "")
    return (0, project.own_field(name).order_key(value))


def _rank(project: Project, issue: Issue, field: str) -> tuple[int, int | str]:
    """What decides the place of an issue for one field."""
    if field == "id":
        return (issue.number, "")
    if field == "priority":
        return (issue.priority, "")
    if field == "status":
        return (project.statuses().index(issue.status), "")
    if field == "title":
        return (0, issue.title.lower())
    if field == "owner":
        return (0, issue.owner)
    if field == "created":
        return (0, issue.created())
    if field == "due":
        return (0 if issue.due else 1, issue.due)
    if field == "worked":
        return (0, issue.minutes())
    if field == "updated":
        return (0, issue.updated())
    return _own_rank(project, issue, field)


def sort_issues(project: Project, issues: list[Issue], keys: list[SortKey]) -> list[Issue]:
    """The issues, which come sorted by id, in the order of the keys."""
    result = list(issues)
    # Sorting keeps the order of equal issues, so the first key comes last.
    for key in reversed(keys):
        field = key.field
        result.sort(key=lambda issue: _rank(project, issue, field), reverse=key.descending)
    return result
