"""The commands that change the store."""

from errors import Refused, UsageError
from forms import NONE, STATUSES
from model import Event, Issue, Project, join_ids, join_numbers
from store import load_project, project_exists, save_issue, save_new_project
from values import (
    read_date,
    read_ids,
    read_name,
    read_priority,
    read_sorted_names,
    read_status,
    read_text,
)

NEXT_STATUSES = {
    "open": ["active", "dropped"],
    "active": ["open", "done", "dropped"],
    "done": ["open"],
    "dropped": ["open"],
}


class Change:
    """A part FIELD=VALUE of `set`; only the value of its field counts.

    `text` is the value as it stands in the files.
    """

    def __init__(self, field: str, value: str) -> None:
        self.field = field
        self.text = ""
        self.priority = 0
        self.labels: list[str] = []
        self.needs: list[int] = []
        if field == "title":
            self.text = read_text(value)
        elif field == "status":
            self.text = read_status(value)
        elif field == "priority":
            self.priority = read_priority(value)
            self.text = str(self.priority)
        elif field == "owner":
            self.text = read_name(value) if value else ""
        elif field == "due":
            self.text = read_date(value) if value else ""
        elif field == "labels":
            self.labels = read_sorted_names(value)
            self.text = ", ".join(self.labels)
        elif field == "needs":
            self.needs = read_ids(value)
            self.text = join_numbers(self.needs)
        else:
            raise UsageError(f"unknown field {field!r}")


def read_change(text: str) -> Change:
    field, sign, value = text.partition("=")
    if not sign:
        raise UsageError(f"{text!r} has no =")
    return Change(field, value.strip())


def _require_person(project: Project, person: str) -> None:
    if person not in project.people:
        raise Refused(f"unknown person {person}")


def _require_labels(project: Project, labels: list[str]) -> None:
    for label in labels:
        if label not in project.labels:
            raise Refused(f"unknown label {label}")


def _require_due_after(created: str, due: str) -> None:
    """An issue cannot be due before it was created; an empty date is none."""
    if due and due < created:
        raise Refused(f"due {due} is before {created}")


def init(folder: str, name: str, people: list[str], labels: list[str]) -> None:
    if project_exists(folder):
        raise Refused(f"{folder} has a project")
    save_new_project(folder, Project(name, people, labels, []))
    print(f"started {name}")


def new(
    folder: str,
    title: str,
    person: str,
    day: str,
    priority: int,
    owner: str,
    due: str,
    labels: list[str],
) -> None:
    project = load_project(folder)
    _require_person(project, person)
    if owner:
        _require_person(project, owner)
    _require_labels(project, labels)
    _require_due_after(day, due)
    number = len(project.issues) + 1
    opened = Event(day, person, "opened")
    issue = Issue(number, title, STATUSES[0], priority, owner, due, labels, [], [opened])
    save_issue(folder, issue)
    print(f"added #{number}")


def _issue_to_change(project: Project, number: int, person: str, day: str) -> Issue:
    """The issue, after the checks that `say` and `set` share."""
    if not project.has_issue(number):
        raise Refused(f"no issue {number}")
    _require_person(project, person)
    issue = project.issue(number)
    if day < issue.updated():
        raise Refused(f"#{number} was changed on {issue.updated()}")
    return issue


def say(folder: str, number: int, text: str, person: str, day: str) -> None:
    project = load_project(folder)
    issue = _issue_to_change(project, number, person, day)
    issue.events.append(Event(day, person, f"says {text}"))
    save_issue(folder, issue)
    print(f"#{number} noted")


def _current_text(issue: Issue, field: str) -> str:
    """The value of a field as it stands in the files."""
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
    return join_numbers(issue.needs)


def _change_status(project: Project, issue: Issue, status: str) -> None:
    if status not in NEXT_STATUSES[issue.status]:
        raise Refused(f"#{issue.number} cannot go from {issue.status} to {status}")
    if status == "done":
        open_needs = project.open_needs(issue)
        if open_needs:
            raise Refused(f"#{issue.number} waits for {join_ids(open_needs)}")
    issue.status = status


def _change_needs(project: Project, issue: Issue, needs: list[int]) -> None:
    for number in needs:
        if not project.has_issue(number):
            raise Refused(f"no issue {number}")
    if project.leads_to(needs, issue.number):
        raise Refused(f"#{issue.number} would need itself")
    issue.needs = needs


def _apply(project: Project, issue: Issue, change: Change) -> None:
    """Checks the rules for the field and sets it."""
    if change.field == "status":
        _change_status(project, issue, change.text)
        return
    if issue.is_closed():
        raise Refused(f"#{issue.number} is {issue.status}")
    if change.field == "title":
        issue.title = change.text
    elif change.field == "priority":
        issue.priority = change.priority
    elif change.field == "owner":
        if change.text:
            _require_person(project, change.text)
        issue.owner = change.text
    elif change.field == "due":
        _require_due_after(issue.created(), change.text)
        issue.due = change.text
    elif change.field == "labels":
        _require_labels(project, change.labels)
        issue.labels = change.labels
    else:
        _change_needs(project, issue, change.needs)


def set_fields(folder: str, number: int, changes: list[Change], person: str, day: str) -> None:
    project = load_project(folder)
    issue = _issue_to_change(project, number, person, day)
    recorded: list[str] = []
    for change in changes:
        old = _current_text(issue, change.field)
        if old == change.text:
            continue
        _apply(project, issue, change)
        recorded.append(f"{change.field} {old or NONE} -> {change.text or NONE}")
    if not recorded:
        print("no change")
        return
    for text in recorded:
        issue.events.append(Event(day, person, text))
    save_issue(folder, issue)
    for text in recorded:
        print(f"#{number} {text}")
