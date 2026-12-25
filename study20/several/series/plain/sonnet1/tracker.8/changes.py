"""The commands that change the store."""

from custom import CustomField
from errors import Refused
from fields import Change, FieldValue, OwnChange, value_text
from model import WORK_START, Event, Issue, Project, join_ids
from store import load_project, project_exists, save_issue, save_project
from times import parse_time, time_text
from workflow import DONE, OPEN, next_statuses

MINUTES_PER_DAY = 24 * 60


def _require_person(project: Project, person: str) -> None:
    if person not in project.people:
        raise Refused(f"unknown person {person}")


def _require_labels(project: Project, labels: list[str]) -> None:
    for label in labels:
        if label not in project.labels:
            raise Refused(f"unknown label {label}")


def _require_due(due: str, created: str) -> None:
    if due and due < created:
        raise Refused(f"due {due} is before {created}")


def init(folder: str, name: str, people: list[str], labels: list[str]) -> None:
    if project_exists(folder):
        raise Refused(f"{folder} has a project")
    save_project(folder, Project(name, people, labels, []))
    print(f"started {name}")


def new(
    folder: str,
    title: str,
    person: str,
    day: str,
    priority: int,
    owner: str,
    labels: list[str],
    due: str,
    own_values: list[OwnChange],
) -> None:
    project = load_project(folder)
    _require_person(project, person)
    if owner:
        _require_person(project, owner)
    _require_labels(project, labels)
    _require_due(due, day)
    number = len(project.issues) + 1
    opened = Event(day, person, "opened")
    issue = Issue(number, title, OPEN, priority, owner, labels, [], [opened], due)
    for change in own_values:
        change.put(issue, change.new_value(project, issue))
    save_issue(folder, project, issue)
    print(f"added #{number}")


def add_field(folder: str, own: CustomField) -> None:
    project = load_project(folder)
    if project.own_field(own.name):
        raise Refused(f"field {own.name} exists")
    project.fields.append(own)
    save_project(folder, project)
    print(f"added field {own.name}")


def set_steps(folder: str, steps: list[str]) -> None:
    project = load_project(folder)
    if project.steps == steps:
        print("no change")
        return
    project.steps = steps
    for issue in project.issues:
        if issue.status not in project.statuses():
            raise Refused(f"#{issue.number} is {issue.status}")
    save_project(folder, project)
    print("steps " + " -> ".join([OPEN] + steps + [DONE]))


def _issue_to_change(project: Project, number: int, person: str, day: str) -> Issue:
    """The issue, after the checks that `say` and `set` share."""
    if not project.has_issue(number):
        raise Refused(f"no issue {number}")
    issue = project.issue(number)
    if issue.archived:
        raise Refused(f"#{number} is archived")
    _require_person(project, person)
    if day < issue.updated():
        raise Refused(f"#{number} was changed on {issue.updated()}")
    return issue


def say(folder: str, numbers: list[int], text: str, person: str, day: str) -> None:
    project = load_project(folder)
    issues: list[Issue] = []
    for number in numbers:
        issue = _issue_to_change(project, number, person, day)
        issue.events.append(Event(day, person, f"says {text}"))
        issues.append(issue)
    for issue in issues:
        save_issue(folder, project, issue)
        print(f"#{issue.number} noted")


def _minutes_on(project: Project, person: str, day: str) -> int:
    """The time the person has worked that day, in all issues together."""
    return sum(
        event.minutes()
        for issue in project.issues
        for event in issue.events
        if event.person == person and event.day == day
    )


def work(folder: str, number: int, time: str, text: str, person: str, day: str) -> None:
    project = load_project(folder)
    issue = _issue_to_change(project, number, person, day)
    if _minutes_on(project, person, day) + parse_time(time) > MINUTES_PER_DAY:
        raise Refused(f"{person} has more than 24h on {day}")
    note = f": {text}" if text else ""
    begun = ""
    if issue.status == OPEN:
        # Work on an open issue begins it.
        begun = f"status {OPEN} -> {project.steps[0]}"
        issue.status = project.steps[0]
        issue.events.append(Event(day, person, begun))
    issue.events.append(Event(day, person, f"{WORK_START}{time}{note}"))
    save_issue(folder, project, issue)
    if begun:
        print(f"#{number} {begun}")
    print(f"#{number} worked {time}, {time_text(issue.minutes())} in all")


def _change_status(project: Project, issue: Issue, status: str, person: str) -> None:
    if status not in next_statuses(project.steps, issue.status):
        raise Refused(f"#{issue.number} cannot go from {issue.status} to {status}")
    if status == DONE:
        open_needs = project.open_needs(issue)
        if open_needs:
            raise Refused(f"#{issue.number} waits for {join_ids(open_needs)}")
        if len(project.steps) > 1 and person == issue.owner:
            raise Refused(f"#{issue.number} has to be finished by somebody else than {person}")
    issue.status = status


def _change_needs(project: Project, issue: Issue, needs: list[int]) -> None:
    for number in needs:
        if not project.has_issue(number):
            raise Refused(f"no issue {number}")
    if project.leads_to(needs, issue.number):
        raise Refused(f"#{issue.number} would need itself")
    issue.needs = needs


def _apply(
    project: Project, issue: Issue, change: Change, value: FieldValue, person: str
) -> None:
    """Checks the rules for the field and sets it."""
    field = change.field
    if field == "status":
        _change_status(project, issue, value, person)
        return
    if issue.is_closed():
        raise Refused(f"#{issue.number} is {issue.status}")
    if field == "needs":
        _change_needs(project, issue, value)
        return
    if field == "owner" and value:
        _require_person(project, value)
    elif field == "labels":
        _require_labels(project, value)
    elif field == "due":
        _require_due(value, issue.created())
    change.put(issue, value)


def _set_issue(
    project: Project, issue: Issue, changes: list[Change], person: str
) -> list[str]:
    """Makes the changes from left to right and returns what is to be recorded."""
    recorded: list[str] = []
    for change in changes:
        new = change.new_value(project, issue)
        old = change.old_value(issue)
        if old == new:
            continue
        _apply(project, issue, change, new, person)
        recorded.append(f"{change.field} {value_text(old)} -> {value_text(new)}")
    return recorded


def set_fields(
    folder: str, numbers: list[int], changes: list[Change], person: str, day: str
) -> None:
    project = load_project(folder)
    changed: list[tuple[Issue, list[str]]] = []
    for number in numbers:
        issue = _issue_to_change(project, number, person, day)
        recorded = _set_issue(project, issue, changes, person)
        if recorded:
            issue.events.extend(Event(day, person, text) for text in recorded)
            changed.append((issue, recorded))
    # Nothing is written before every issue has passed all checks.
    for issue, recorded in changed:
        save_issue(folder, project, issue)
        for text in recorded:
            print(f"#{issue.number} {text}")
    if not changed:
        print("no change")
