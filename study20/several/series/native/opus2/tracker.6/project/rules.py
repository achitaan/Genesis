"""The rules for working on issues. A broken rule raises Refusal."""

from errors import Refusal
from project.edits import Edit, new_value
from project.files import Project
from project.issue import Event, Issue, or_none
from project.store import Store
from project.values import split_list
from project.worktime import MINUTES_OF_DAY

NEXT_STATUSES: dict[str, list[str]] = {
    "open": ["active", "dropped"],
    "active": ["open", "done", "dropped"],
    "done": ["open"],
    "dropped": ["open"],
}


def require_person(project: Project, person: str) -> None:
    if person not in project.people:
        raise Refusal("unknown person " + person)


def require_labels(project: Project, labels: list[str]) -> None:
    for label in labels:
        if label not in project.labels:
            raise Refusal("unknown label " + label)


def require_due(due: str, created: str) -> None:
    if due != "" and due < created:
        raise Refusal(f"due {due} is before {created}")


def issue_to_change(store: Store, number: int, person: str, day: str) -> Issue:
    """The issue, if this person may change it on this day."""
    issue = store.issue(number)
    require_person(store.project, person)
    if day < issue.updated():
        raise Refusal(f"#{number} was changed on {issue.updated()}")
    return issue


def require_time_left(store: Store, person: str, day: str, minutes: int) -> None:
    """Refuses work that makes the day of a person longer than a day."""
    for issue in store.issues:
        for event in issue.events:
            if event.day == day and event.person == person:
                minutes += event.minutes()
    if minutes > MINUTES_OF_DAY:
        raise Refusal(f"{person} has more than 24h on {day}")


def apply_edit(store: Store, issue: Issue, edit: Edit, person: str, day: str) -> None:
    """Changes a field and records it, unless it has the value already."""
    old = issue.field(edit.field)
    value = new_value(store.project, issue, edit)
    if old == value:
        return
    if edit.field != "status" and issue.is_closed():
        raise Refusal(f"#{issue.number} is {issue.status}")
    if edit.field == "owner" and value != "":
        require_person(store.project, value)
    elif edit.field == "due":
        require_due(value, issue.created())
    elif edit.field == "labels":
        require_labels(store.project, split_list(value))
    elif edit.field == "status":
        check_status(store, issue, value)
    elif edit.field == "needs":
        check_needs(store, issue, [int(part) for part in split_list(value)])
    issue.set_field(edit.field, value)
    text = f"{edit.field} {or_none(old)} -> {or_none(value)}"
    issue.events.append(Event(day, person, text))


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
