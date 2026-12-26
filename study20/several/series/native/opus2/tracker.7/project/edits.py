"""The changes that `set` makes to a field."""

from errors import Refusal
from project.dates import date_of_day, day_number
from project.files import FIELDS, Project
from project.issue import Issue
from project.values import parse_ids, split_list

SET = "="
ADD = "+="
TAKE = "-="


class Edit:
    """FIELD=VALUE, FIELD+=VALUE or FIELD-=VALUE.

    Lists have the form that they have in the file. The value of a field of
    the project is not checked yet.
    """

    def __init__(self, field: str, operator: str, value: str) -> None:
        self.field = field
        self.operator = operator
        self.value = value


def new_value(project: Project, issue: Issue, edit: Edit) -> str:
    """The whole new value of the field, in the form of the file."""
    if edit.field not in FIELDS:
        return own_value(project, edit)
    if edit.field == "status":
        project.require_status(edit.value)
    if edit.operator == SET:
        return edit.value
    if edit.field == "priority":
        return moved_priority(issue.priority, edit)
    if edit.field == "due":
        if issue.due == "":
            raise Refusal(f"#{issue.number} has no due date")
        return moved_date(issue.due, edit)
    parts = changed_parts(split_list(issue.field(edit.field)), edit)
    if edit.field == "needs":
        ids = parse_ids(", ".join(parts)) or []
        return ", ".join([str(number) for number in ids])
    return ", ".join(sorted(parts))


def own_value(project: Project, edit: Edit) -> str:
    """The new value of a field that the project defines."""
    field = project.required_field(edit.field)
    if edit.value != "" and not field.allows(edit.value):
        raise Refusal(f"{edit.field} cannot be {edit.value}")
    return field.tidied(edit.value)


def moved_priority(priority: str, edit: Edit) -> str:
    amount = int(edit.value)
    if edit.operator == TAKE:
        amount = -amount
    return str(max(1, min(5, int(priority) + amount)))


def moved_date(date: str, edit: Edit) -> str:
    days = int(edit.value)
    if edit.operator == TAKE:
        days = -days
    return date_of_day(day_number(date) + days)


def changed_parts(parts: list[str], edit: Edit) -> list[str]:
    """The parts of a list with those of the edit added or taken away."""
    named = split_list(edit.value)
    rest = [part for part in parts if part not in named]
    return rest + named if edit.operator == ADD else rest
