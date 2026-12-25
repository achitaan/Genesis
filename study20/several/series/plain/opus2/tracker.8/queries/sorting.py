"""Sorts issues by several keys."""

from errors import UsageError
from project.files import Project
from project.issue import Issue
from project.ownfields import is_field_name
from project.rules import require_own_field
from project.values import split_list

SORT_FIELDS = ["id", "title", "status", "priority", "owner", "due", "created", "updated", "worked"]
NUMBER_WIDTH = 12  # more digits than any number has


class SortKey:
    """One of SORT_FIELDS or a field of the project's own."""

    def __init__(self, field: str, descending: bool) -> None:
        self.field = field
        self.descending = descending


def parse_sort_keys(text: str) -> list[SortKey]:
    keys: list[SortKey] = []
    for part in split_list(text):
        descending = part.endswith(":desc")
        field = part[:-len(":desc")] if descending else part
        if field not in SORT_FIELDS and not is_field_name(field):
            raise UsageError("cannot sort by " + part)
        keys.append(SortKey(field, descending))
    return keys


def check_sort_keys(project: Project, keys: list[SortKey]) -> None:
    for key in keys:
        if is_field_name(key.field):
            require_own_field(project, key.field)


def sort_issues(project: Project, issues: list[Issue], keys: list[SortKey]) -> list[Issue]:
    """Sorts issues that are in the order of their numbers.

    Sorting is stable, also in reverse, so the last key comes first.
    """
    result = list(issues)
    for key in reversed(keys):
        order: dict[int, tuple[bool, str]] = {}
        for issue in issues:
            order[issue.number] = sort_place(project, issue, key.field)
        result.sort(key=lambda issue: order[issue.number], reverse=key.descending)
    return result


def sort_place(project: Project, issue: Issue, name: str) -> tuple[bool, str]:
    """The place in a field: whether it comes after all values, and its text."""
    own_field = project.own_field(name)
    if own_field is None:
        return (name == "due" and issue.due == "", sort_text(project, issue, name))
    value = issue.field(name)
    if value == "":
        return (True, "")
    return (False, own_field.kind.order_text(value))


def sort_text(project: Project, issue: Issue, field: str) -> str:
    """A text whose order is the order of the issues in this field."""
    if field == "id":
        return str(issue.number).zfill(NUMBER_WIDTH)
    if field == "title":
        return issue.title.lower()
    if field == "status":
        return str(project.statuses().index(issue.status)).zfill(NUMBER_WIDTH)
    if field == "created":
        return issue.created()
    if field == "updated":
        return issue.updated()
    if field == "worked":
        return str(issue.worked()).zfill(NUMBER_WIDTH)
    return issue.field(field)
