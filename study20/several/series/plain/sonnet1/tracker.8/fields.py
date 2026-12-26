"""The parts `FIELD=VALUE`, `FIELD+=VALUE` and `FIELD-=VALUE` of `set`.

A field of every issue has the name of the attribute of Issue that it sets, and
a value of the same type as that attribute. A field that a project has of its
own has a text as value.
"""

from dataclasses import dataclass

from custom import is_field_name
from dates import shift_day
from errors import Refused, UsageError
from forms import NONE
from model import Issue, Project, join_numbers
from values import (
    read_count,
    read_date,
    read_ids,
    read_name,
    read_priority,
    read_sorted_names,
    read_text,
)

FieldValue = str | int | list[str] | list[int]

# How the VALUE of `FIELD=VALUE` is read.
READERS = {
    "title": read_text,
    "status": read_name,
    "priority": read_priority,
    "owner": lambda text: read_name(text) if text else "",
    "labels": read_sorted_names,
    "needs": read_ids,
    "due": lambda text: read_date(text) if text else "",
}

# How the VALUE of `FIELD+=VALUE` and `FIELD-=VALUE` is read.
AMOUNT_READERS = {
    "labels": read_sorted_names,
    "needs": read_ids,
    "priority": read_priority,
    "due": read_count,
}

LOWEST_PRIORITY = 1
HIGHEST_PRIORITY = 5


@dataclass
class Change:
    field: str
    operator: str  # "=", "+=" or "-="
    value: FieldValue  # the new value; with += and -= what is added or taken

    def old_value(self, issue: Issue) -> FieldValue:
        return getattr(issue, self.field)

    def put(self, issue: Issue, value: FieldValue) -> None:
        setattr(issue, self.field, value)

    def new_value(self, project: Project, issue: Issue) -> FieldValue:
        """The value that the field of the issue is to get."""
        if self.field == "status" and self.value not in project.statuses():
            raise Refused(f"unknown status {self.value}")
        if self.operator == "=":
            return self.value
        adds = self.operator == "+="
        if self.field == "priority":
            result = issue.priority + (self.value if adds else -self.value)
            return min(max(result, LOWEST_PRIORITY), HIGHEST_PRIORITY)
        if self.field == "due":
            if not issue.due:
                raise Refused(f"#{issue.number} has no due date")
            return shift_day(issue.due, self.value if adds else -self.value)
        old = set(getattr(issue, self.field))
        parts = set(self.value)
        return sorted(old | parts if adds else old - parts)


class OwnChange(Change):
    """`NAME=VALUE` for a field that only the project knows about."""

    def old_value(self, issue: Issue) -> str:
        return issue.custom.get(self.field, "")

    def put(self, issue: Issue, value: str) -> None:
        if value:
            issue.custom[self.field] = value
        else:
            issue.custom.pop(self.field, None)

    def new_value(self, project: Project, issue: Issue) -> str:
        own = project.own_field(self.field)
        if own is None:
            raise Refused(f"unknown field {self.field}")
        value = own.fit(self.value)
        if value is None:
            raise Refused(f"{self.field} cannot be {self.value}")
        return value


def read_change(text: str) -> Change:
    field, sign, value = text.partition("=")
    if not sign:
        raise UsageError(f"{text!r} has no =")
    value = value.strip()
    if field.endswith(("+", "-")):
        field, operator = field[:-1], field[-1] + sign
        if field not in AMOUNT_READERS:
            raise UsageError(f"{operator} does not go with {field!r}")
        if not value:
            raise UsageError(f"{operator} needs a value")
        return Change(field, operator, AMOUNT_READERS[field](value))
    if field not in READERS:
        if is_field_name(field):
            return OwnChange(field, sign, value)
        raise UsageError(f"unknown field {field!r}")
    return Change(field, sign, READERS[field](value))


def value_text(value: FieldValue) -> str:
    """A value as it stands in an event."""
    if isinstance(value, list):
        if value and isinstance(value[0], int):
            return join_numbers(value)
        return ", ".join(value) or NONE
    return str(value) or NONE


def read_own_value(text: str) -> OwnChange:
    """A part NAME=VALUE of `new`."""
    name, sign, value = text.partition("=")
    if not sign or not is_field_name(name):
        raise UsageError(f"{text!r} does not give a value to an own field")
    return OwnChange(name, sign, value.strip())
