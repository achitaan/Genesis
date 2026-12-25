"""Sorts issues by the keys of --sort."""

from dataclasses import dataclass

from errors import UsageError
from forms import STATUSES, split_list
from model import Issue

SORT_FIELDS = ["id", "title", "status", "priority", "owner", "created", "updated", "due"]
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
        if field not in SORT_FIELDS:
            raise UsageError(f"cannot sort by {part!r}")
        keys.append(SortKey(field, descending))
    return keys


def _rank(issue: Issue, field: str) -> tuple[int, str]:
    """What decides the place of an issue for one field."""
    if field == "id":
        return (issue.number, "")
    if field == "priority":
        return (issue.priority, "")
    if field == "status":
        return (STATUSES.index(issue.status), "")
    if field == "title":
        return (0, issue.title.lower())
    if field == "owner":
        return (0, issue.owner)
    if field == "due":
        return (0, issue.due) if issue.due else (1, "")
    if field == "created":
        return (0, issue.created())
    return (0, issue.updated())


def sort_issues(issues: list[Issue], keys: list[SortKey]) -> list[Issue]:
    """The issues, which come sorted by id, in the order of the keys."""
    result = list(issues)
    # Sorting keeps the order of equal issues, so the first key comes last.
    for key in reversed(keys):
        field = key.field
        result.sort(key=lambda issue: _rank(issue, field), reverse=key.descending)
    return result
