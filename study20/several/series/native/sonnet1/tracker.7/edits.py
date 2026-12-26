"""The parts FIELD=VALUE, FIELD+=VALUE and FIELD-=VALUE of `set`."""

from dates import add_days
from errors import Refused, UsageError
from fields import is_field_name
from model import Issue, Project, join_numbers
from values import (
    read_count,
    read_date,
    read_ids,
    read_name,
    read_priority,
    read_sorted_names,
    read_status,
    read_text,
)

SET = "="
ADD = "+="
TAKE = "-="
# The fields to which something can be added and from which it can be taken.
ADJUSTABLE_FIELDS = ["labels", "needs", "priority", "due"]
LOWEST_PRIORITY_NUMBER = 1
HIGHEST_PRIORITY_NUMBER = 5


class Change:
    """One part of `set`; only the values that fit its field and operator count.

    With `=`, `text` is the value as it stands in the files. Whether the project
    has an own field, and whether the value fits it, is only seen by `in_full`.
    """

    def __init__(self, field: str, operator: str, value: str) -> None:
        self.field = field
        self.operator = operator
        self.own = False  # an own field of a project
        self.text = ""
        self.number = 0  # a priority, or the days by which a due date moves
        self.labels: list[str] = []
        self.needs: list[int] = []
        if operator != SET:
            self._check_adjustment(value)
        if field == "title":
            self.text = read_text(value)
        elif field == "status":
            self.text = read_status(value)
        elif field == "priority":
            self.number = read_priority(value)
            self.text = str(self.number)
        elif field == "owner":
            self.text = read_name(value) if value else ""
        elif field == "due":
            if operator != SET:
                self.number = read_count(value)
            elif value:
                self.text = read_date(value)
        elif field == "labels":
            self.labels = read_sorted_names(value)
            self.text = ", ".join(self.labels)
        elif field == "needs":
            self.needs = read_ids(value)
            self.text = join_numbers(self.needs)
        elif is_field_name(field):
            self.own = True
            self.text = value
        else:
            raise UsageError(f"unknown field {field!r}")

    def _check_adjustment(self, value: str) -> None:
        if self.field not in ADJUSTABLE_FIELDS:
            raise UsageError(f"{self.operator} does not go with {self.field!r}")
        if not value:
            raise UsageError(f"{self.operator} needs a value")


def read_change(text: str) -> Change:
    field, sign, value = text.partition(SET)
    if not sign:
        raise UsageError(f"{text!r} has no =")
    operator = SET
    if field.endswith("+"):
        operator = ADD
        field = field[:-1]
    elif field.endswith("-"):
        operator = TAKE
        field = field[:-1]
    return Change(field, operator, value.strip())


def current_text(issue: Issue, field: str) -> str:
    """The value of a field as it stands in the files."""
    if field in issue.values:
        return issue.values[field]
    if field == "title":
        return issue.title
    if field == "status":
        return issue.status
    if field == "priority":
        return str(issue.priority)
    if field == "owner":
        return issue.owner
    if field == "due":
        return issue.due
    if field == "labels":
        return ", ".join(issue.labels)
    if field == "needs":
        return join_numbers(issue.needs)
    return ""  # an own field without a value


def _new_priority(issue: Issue, change: Change) -> str:
    step = change.number if change.operator == ADD else -change.number
    priority = issue.priority + step
    return str(min(max(priority, LOWEST_PRIORITY_NUMBER), HIGHEST_PRIORITY_NUMBER))


def _new_due(issue: Issue, change: Change) -> str:
    if not issue.due:
        raise Refused(f"#{issue.number} has no due date")
    days = change.number if change.operator == ADD else -change.number
    return add_days(issue.due, days)


def _new_labels(issue: Issue, change: Change) -> str:
    if change.operator == ADD:
        labels = set(issue.labels) | set(change.labels)
    else:
        labels = set(issue.labels) - set(change.labels)
    return ", ".join(sorted(labels))


def _new_needs(issue: Issue, change: Change) -> str:
    if change.operator == ADD:
        needs = set(issue.needs) | set(change.needs)
    else:
        needs = set(issue.needs) - set(change.needs)
    return join_numbers(sorted(needs))


def own_value(project: Project, name: str, value: str) -> str:
    """The value of an own field as it stands in the files, empty for no value."""
    if not project.has_field(name):
        raise Refused(f"unknown field {name}")
    if not value:
        return ""
    tidied = project.field(name).tidied(value)
    if not tidied:
        raise Refused(f"{name} cannot be {value}")
    return tidied


def in_full(project: Project, issue: Issue, change: Change) -> Change:
    """The change with `=` that has the same effect on the issue at this moment."""
    if change.own:
        return Change(change.field, SET, own_value(project, change.field, change.text))
    if change.field == "status" and change.text not in project.statuses():
        raise Refused(f"unknown status {change.text}")
    if change.operator == SET:
        return change
    if change.field == "priority":
        value = _new_priority(issue, change)
    elif change.field == "due":
        value = _new_due(issue, change)
    elif change.field == "labels":
        value = _new_labels(issue, change)
    else:
        value = _new_needs(issue, change)
    return Change(change.field, SET, value)
