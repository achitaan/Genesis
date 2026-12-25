"""The commands that change the store."""

from edits import Change, current_text, in_full, own_value
from errors import Refused
from fields import OwnField
from forms import NONE
from model import Event, Issue, Project, join_ids
from store import load_project, project_exists, save_issue, save_project
from workflow import DEFAULT_STEPS, DONE_STATUS, OPEN, can_go, statuses_with
from worktime import format_time, minutes_of_event, parse_time, work_event

MINUTES_PER_DAY = 24 * 60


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
    save_project(folder, Project(name, people, labels, [], [], DEFAULT_STEPS))
    print(f"started {name}")


def add_field(folder: str, field: OwnField) -> None:
    project = load_project(folder)
    if project.has_field(field.name):
        raise Refused(f"field {field.name} exists")
    project.fields.append(field)
    save_project(folder, project)
    print(f"added field {field.name}")


def set_steps(folder: str, steps: list[str]) -> None:
    project = load_project(folder)
    statuses = statuses_with(steps)
    for issue in project.issues:
        if issue.status not in statuses:
            raise Refused(f"#{issue.number} is {issue.status}")
    if steps == project.steps:
        print("no change")
        return
    project.steps = steps
    save_project(folder, project)
    print(f"steps {' -> '.join(statuses)}")


def _own_values(project: Project, assignments: list[tuple[str, str]]) -> dict[str, str]:
    """The values of the own fields of a new issue; the last one given counts."""
    values: dict[str, str] = {}
    for name, value in assignments:
        tidied = own_value(project, name, value)
        if tidied:
            values[name] = tidied
        elif name in values:
            del values[name]
    return values


def new(
    folder: str,
    title: str,
    person: str,
    day: str,
    priority: int,
    owner: str,
    due: str,
    labels: list[str],
    assignments: list[tuple[str, str]],
) -> None:
    project = load_project(folder)
    _require_person(project, person)
    if owner:
        _require_person(project, owner)
    _require_labels(project, labels)
    _require_due_after(day, due)
    values = _own_values(project, assignments)
    number = len(project.issues) + 1
    opened = Event(day, person, "opened")
    issue = Issue(number, title, OPEN, priority, owner, due, labels, [], [opened], values, False)
    save_issue(folder, project, issue)
    print(f"added #{number}")


def _issue_to_change(project: Project, number: int, person: str, day: str) -> Issue:
    """The issue, after the checks that `say` and `set` share."""
    if not project.has_issue(number):
        raise Refused(f"no issue {number}")
    if project.issue(number).archived:
        raise Refused(f"#{number} is archived")
    _require_person(project, person)
    issue = project.issue(number)
    if day < issue.updated():
        raise Refused(f"#{number} was changed on {issue.updated()}")
    return issue


def say(folder: str, numbers: list[int], text: str, person: str, day: str) -> None:
    project = load_project(folder)
    noted: list[Issue] = []
    for number in numbers:
        issue = _issue_to_change(project, number, person, day)
        issue.events.append(Event(day, person, f"says {text}"))
        noted.append(issue)
    # Only now is it certain that nothing is refused.
    for issue in noted:
        save_issue(folder, project, issue)
        print(f"#{issue.number} noted")


def _minutes_on(project: Project, person: str, day: str) -> int:
    """The time of work of a person on a day, in all issues."""
    total = 0
    for issue in project.issues:
        for event in issue.events:
            if event.person == person and event.day == day:
                total += minutes_of_event(event.text)
    return total


def work(folder: str, number: int, time: str, note: str, person: str, day: str) -> None:
    project = load_project(folder)
    issue = _issue_to_change(project, number, person, day)
    if _minutes_on(project, person, day) + parse_time(time) > MINUTES_PER_DAY:
        raise Refused(f"{person} has more than 24h on {day}")
    recorded: list[str] = []
    if issue.status == OPEN:
        recorded.append(f"status {OPEN} -> {project.steps[0]}")
        issue.status = project.steps[0]
    for text in recorded:
        issue.events.append(Event(day, person, text))
    issue.events.append(Event(day, person, work_event(time, note)))
    save_issue(folder, project, issue)
    for text in recorded:
        print(f"#{number} {text}")
    print(f"#{number} worked {time}, {format_time(issue.minutes())} in all")


def _change_status(project: Project, issue: Issue, status: str, person: str) -> None:
    if not can_go(project.steps, issue.status, status):
        raise Refused(f"#{issue.number} cannot go from {issue.status} to {status}")
    if status == DONE_STATUS:
        open_needs = project.open_needs(issue)
        if open_needs:
            raise Refused(f"#{issue.number} waits for {join_ids(open_needs)}")
        if len(project.steps) >= 2 and person == issue.owner:
            raise Refused(f"#{issue.number} has to be finished by somebody else than {person}")
    issue.status = status


def _change_needs(project: Project, issue: Issue, needs: list[int]) -> None:
    for number in needs:
        if not project.has_issue(number):
            raise Refused(f"no issue {number}")
    if project.leads_to(needs, issue.number):
        raise Refused(f"#{issue.number} would need itself")
    issue.needs = needs


def _apply(project: Project, issue: Issue, change: Change, person: str) -> None:
    """Checks the rules for the field and sets it."""
    if change.field == "status":
        _change_status(project, issue, change.text, person)
        return
    if issue.is_closed():
        raise Refused(f"#{issue.number} is {issue.status}")
    if change.own:
        if change.text:
            issue.values[change.field] = change.text
        else:
            del issue.values[change.field]
    elif change.field == "title":
        issue.title = change.text
    elif change.field == "priority":
        issue.priority = change.number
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


def _change_issue(
    project: Project, issue: Issue, changes: list[Change], person: str, day: str
) -> list[str]:
    """Makes the changes from left to right and returns the events added."""
    recorded: list[str] = []
    for change in changes:
        full = in_full(project, issue, change)
        old = current_text(issue, full.field)
        if old == full.text:
            continue
        _apply(project, issue, full, person)
        recorded.append(f"{full.field} {old or NONE} -> {full.text or NONE}")
    for text in recorded:
        issue.events.append(Event(day, person, text))
    return recorded


def set_fields(
    folder: str, numbers: list[int], changes: list[Change], person: str, day: str
) -> None:
    project = load_project(folder)
    changed: list[Issue] = []
    lines: list[str] = []
    for number in numbers:
        issue = _issue_to_change(project, number, person, day)
        recorded = _change_issue(project, issue, changes, person, day)
        if recorded:
            changed.append(issue)
            lines.extend([f"#{number} {text}" for text in recorded])
    for issue in changed:
        save_issue(folder, project, issue)
    print("\n".join(lines) if lines else "no change")
