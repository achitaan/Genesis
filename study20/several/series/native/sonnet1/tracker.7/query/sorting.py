"""Sorts issues by the keys of --sort."""

from dataclasses import dataclass

from errors import Refused, UsageError
from fields import OwnField, is_field_name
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


def _rank(project: Project, issue: Issue, field: str) -> tuple[int, str]:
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
    if field == "due":
        return (0, issue.due) if issue.due else (1, "")
    if field == "worked":
        return (issue.minutes(), "")
    if field == "created":
        return (0, issue.created())
    return (0, issue.updated())


def check_sort_keys(project: Project, keys: list[SortKey]) -> None:
    """Raises Refused for the first key that names no field of the project."""
    for key in keys:
        if key.field not in SORT_FIELDS and not project.has_field(key.field):
            raise Refused(f"unknown field {key.field}")


def _own_rank(issue: Issue, field: OwnField) -> tuple[int, int, str]:
    """Like _rank for an own field; issues without a value come last."""
    value = issue.values.get(field.name, "")
    if not value:
        return (1, 0, "")
    number, text = field.rank(value)
    return (0, number, text)


def _sort_by_own(issues: list[Issue], field: OwnField, descending: bool) -> None:
    issues.sort(key=lambda issue: _own_rank(issue, field), reverse=descending)


def _sort_by(project: Project, issues: list[Issue], field: str, descending: bool) -> None:
    issues.sort(key=lambda issue: _rank(project, issue, field), reverse=descending)


def sort_issues(project: Project, issues: list[Issue], keys: list[SortKey]) -> list[Issue]:
    """The issues, which come sorted by id, in the order of the keys."""
    result = list(issues)
    # Sorting keeps the order of equal issues, so the first key comes last.
    for key in reversed(keys):
        if key.field in SORT_FIELDS:
            _sort_by(project, result, key.field, key.descending)
        else:
            _sort_by_own(result, project.field(key.field), key.descending)
    return result
