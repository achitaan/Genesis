"""Sorts issues by several keys."""

from errors import UsageError
from project.files import Project
from project.issue import Issue
from project.ownfields import is_own_name
from project.values import MOST_DIGITS, split_list

SORT_FIELDS = ["id", "title", "status", "priority", "owner", "due", "created", "updated", "worked"]
AFTER_ALL_DATES = "x"


class SortKey:
    def __init__(self, field: str, descending: bool) -> None:
        self.field = field
        self.descending = descending


def parse_sort_keys(text: str) -> list[SortKey]:
    keys: list[SortKey] = []
    for part in split_list(text):
        descending = part.endswith(":desc")
        field = part[:-len(":desc")] if descending else part
        if field not in SORT_FIELDS and not is_own_name(field):
            raise UsageError("cannot sort by " + part)
        keys.append(SortKey(field, descending))
    return keys


def check_sort_keys(project: Project, keys: list[SortKey]) -> None:
    for key in keys:
        if key.field not in SORT_FIELDS:
            project.required_field(key.field)


def sort_issues(project: Project, issues: list[Issue], keys: list[SortKey]) -> list[Issue]:
    """Sorts issues that are in the order of their numbers.

    Sorting is stable, also in reverse, so the last key comes first.
    """
    result = list(issues)
    for key in reversed(keys):
        field = key.field
        result.sort(key=lambda issue: sort_text(project, issue, field), reverse=key.descending)
    return result


def sort_text(project: Project, issue: Issue, field: str) -> str:
    """A text whose order is the order of the issues in this field."""
    if field == "id":
        return str(issue.number).zfill(4)
    if field == "title":
        return issue.title.lower()
    if field == "status":
        return str(project.statuses().index(issue.status)).zfill(MOST_DIGITS)
    if field == "due":
        return issue.due if issue.due != "" else AFTER_ALL_DATES
    if field == "created":
        return issue.created()
    if field == "updated":
        return issue.updated()
    if field == "worked":
        return str(issue.minutes()).zfill(MOST_DIGITS)
    if field in SORT_FIELDS:
        return issue.field(field)
    return project.required_field(field).order_text(issue.field(field))
