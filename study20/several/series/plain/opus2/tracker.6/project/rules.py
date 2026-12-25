"""The rules for working on issues. A broken rule raises Refusal."""

from errors import Refusal
from project.files import FIELDS, Project
from project.issue import Event, Issue, or_none
from project.ownfields import OwnField
from project.store import Store
from project.values import move_date, split_list

NEXT_STATUSES: dict[str, list[str]] = {
    "open": ["active", "dropped"],
    "active": ["open", "done", "dropped"],
    "done": ["open"],
    "dropped": ["open"],
}


MINUTES_IN_DAY = 24 * 60
REPLACE = "="
ADD = "+="
TAKE_AWAY = "-="


class Edit:
    """A FIELD=VALUE, FIELD+=VALUE or FIELD-=VALUE.

    The value has the form that it has in the file; for += and -= of due it
    is a number of days. For a field of the project's own it is the text of
    the command line, because only the project tells which values fit.
    """

    def __init__(self, field: str, operation: str, value: str) -> None:
        self.field = field
        self.operation = operation
        self.value = value


def require_person(project: Project, person: str) -> None:
    if person not in project.people:
        raise Refusal("unknown person " + person)


def require_labels(project: Project, labels: list[str]) -> None:
    for label in labels:
        if label not in project.labels:
            raise Refusal("unknown label " + label)


def check_due(due: str, created: str) -> None:
    """An issue may have no due date, but not one before its first day."""
    if due != "" and due < created:
        raise Refusal(f"due {due} is before {created}")


def issue_to_change(store: Store, number: int, person: str, day: str) -> Issue:
    """The issue, if this person may change it on this day."""
    issue = store.issue(number)
    require_person(store.project, person)
    if day < issue.updated():
        raise Refusal(f"#{number} was changed on {issue.updated()}")
    return issue


def check_work(store: Store, issue: Issue, minutes: int, person: str, day: str) -> None:
    """Work needs an issue that was begun and fits into the person's day."""
    if issue.status == "open":
        raise Refusal(f"#{issue.number} is open")
    for other in store.issues:
        for event in other.events:
            if event.person == person and event.day == day:
                minutes += event.worked()
    if minutes > MINUTES_IN_DAY:
        raise Refusal(f"{person} has more than 24h on {day}")


def apply_edit(store: Store, issue: Issue, edit: Edit, person: str, day: str) -> None:
    """Changes a field and records it, unless it has the value already."""
    old = issue.field(edit.field)
    new = edited_value(store.project, issue, edit)
    if old == new:
        return
    if edit.field != "status" and issue.is_closed():
        raise Refusal(f"#{issue.number} is {issue.status}")
    if edit.field == "owner" and new != "":
        require_person(store.project, new)
    elif edit.field == "due":
        check_due(new, issue.created())
    elif edit.field == "labels":
        require_labels(store.project, split_list(new))
    elif edit.field == "status":
        check_status(store, issue, new)
    elif edit.field == "needs":
        check_needs(store, issue, [int(part) for part in split_list(new)])
    issue.set_field(edit.field, new)
    text = f"{edit.field} {or_none(old)} -> {or_none(new)}"
    issue.events.append(Event(day, person, text))


def edited_value(project: Project, issue: Issue, edit: Edit) -> str:
    """The whole new value of the field, in the form of the file."""
    if edit.field not in FIELDS:
        return own_field_value(project, edit)
    if edit.operation == REPLACE:
        return edit.value
    old = issue.field(edit.field)
    if edit.field == "labels":
        return ", ".join(sorted(edited_parts(old, edit)))
    if edit.field == "needs":
        return ", ".join(sorted(edited_parts(old, edit), key=int))
    amount = int(edit.value) if edit.operation == ADD else -int(edit.value)
    if edit.field == "priority":
        return str(min(max(int(old) + amount, 1), 5))
    if old == "":
        raise Refusal(f"#{issue.number} has no due date")
    return move_date(old, amount)


def require_own_field(project: Project, name: str) -> OwnField:
    field = project.own_field(name)
    if field is None:
        raise Refusal("unknown field " + name)
    return field


def own_field_value(project: Project, edit: Edit) -> str:
    """The value for one of the project's own fields; empty for none."""
    field = require_own_field(project, edit.field)
    if edit.value == "":
        return ""
    value = field.kind.read_value(edit.value)
    if value is None:
        raise Refusal(f"{edit.field} cannot be {edit.value}")
    return value


def edited_parts(old: str, edit: Edit) -> set[str]:
    """The parts of a list after adding some or taking some away."""
    parts = set(split_list(old))
    named = set(split_list(edit.value))
    return parts | named if edit.operation == ADD else parts - named


def check_status(store: Store, issue: Issue, status: str) -> None:
    if status not in NEXT_STATUSES[issue.status]:
        raise Refusal(f"#{issue.number} cannot go from {issue.status} to {status}")
    if status == "done":
        waiting = store.open_needs(issue)
        if waiting:
            numbers = ", ".join([f"#{number}" for number in waiting])
            raise Refusal(f"#{issue.number} waits for {numbers}")


def check_needs(store: Store, issue: Issue, needs: list[int]) -> None:
    for number in needs:
        if not store.has(number):
            raise Refusal(f"no issue {number}")
    seen: set[int] = set()
    waiting = list(needs)
    while waiting:
        number = waiting.pop()
        if number == issue.number:
            raise Refusal(f"#{number} would need itself")
        if number not in seen:
            seen.add(number)
            waiting.extend(store.issue(number).needs)
