"""The rules for working on issues. A broken rule raises Refusal."""

from errors import Refusal
from project.files import Project
from project.issue import Event, Issue, or_none
from project.store import Store
from project.values import split_list

NEXT_STATUSES: dict[str, list[str]] = {
    "open": ["active", "dropped"],
    "active": ["open", "done", "dropped"],
    "done": ["open"],
    "dropped": ["open"],
}


class Edit:
    """A FIELD=VALUE; the value has the form that it has in the file."""

    def __init__(self, field: str, value: str) -> None:
        self.field = field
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


def apply_edit(store: Store, issue: Issue, edit: Edit, person: str, day: str) -> bool:
    """Changes a field and records it; False if it has the value already."""
    old = issue.field(edit.field)
    if old == edit.value:
        return False
    if edit.field != "status" and issue.is_closed():
        raise Refusal(f"#{issue.number} is {issue.status}")
    if edit.field == "owner" and edit.value != "":
        require_person(store.project, edit.value)
    elif edit.field == "due":
        check_due(edit.value, issue.created())
    elif edit.field == "labels":
        require_labels(store.project, split_list(edit.value))
    elif edit.field == "status":
        check_status(store, issue, edit.value)
    elif edit.field == "needs":
        check_needs(store, issue, [int(part) for part in split_list(edit.value)])
    issue.set_field(edit.field, edit.value)
    text = f"{edit.field} {or_none(old)} -> {or_none(edit.value)}"
    issue.events.append(Event(day, person, text))
    return True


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
