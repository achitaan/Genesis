"""Sorts issues by several keys."""

from errors import UsageError
from project.issue import Issue
from project.values import STATUSES, split_list

AFTER_ALL_DATES = "~"
SORT_FIELDS = ["id", "title", "status", "priority", "owner", "due", "created", "updated"]


class SortKey:
    def __init__(self, field: str, descending: bool) -> None:
        self.field = field
        self.descending = descending


def parse_sort_keys(text: str) -> list[SortKey]:
    keys: list[SortKey] = []
    for part in split_list(text):
        descending = part.endswith(":desc")
        field = part[:-len(":desc")] if descending else part
        if field not in SORT_FIELDS:
            raise UsageError("cannot sort by " + part)
        keys.append(SortKey(field, descending))
    return keys


def sort_issues(issues: list[Issue], keys: list[SortKey]) -> list[Issue]:
    """Sorts issues that are in the order of their numbers.

    Sorting is stable, also in reverse, so the last key comes first.
    """
    result = list(issues)
    for key in reversed(keys):
        field = key.field
        result.sort(key=lambda issue: sort_text(issue, field), reverse=key.descending)
    return result


def sort_text(issue: Issue, field: str) -> str:
    """A text whose order is the order of the issues in this field."""
    if field == "id":
        return str(issue.number).zfill(4)
    if field == "title":
        return issue.title.lower()
    if field == "status":
        return str(STATUSES.index(issue.status))
    if field == "due":
        return issue.due if issue.due != "" else AFTER_ALL_DATES
    if field == "created":
        return issue.created()
    if field == "updated":
        return issue.updated()
    return issue.field(field)
