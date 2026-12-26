"""The fields of `set`: their values, their rules and how they are changed."""
from commands.rules import (Refused, check_due, check_labels, check_person)
from field_changes import SET_FIELDS, Change
from model.dates import add_days
from model.issue import Issue, Project, join_ids
from model.own_fields import fits
from model.store import Store
from model.values import normalize_text, unique_ids, unique_names


def shown(value: str) -> str:
    return value if value != "" else "none"


def current_value(issue: Issue, field: str) -> str:
    if field == "title":
        return issue.title
    if field == "status":
        return issue.status
    if field == "priority":
        return str(issue.priority)
    if field == "owner":
        return issue.owner
    if field == "labels":
        return ", ".join(issue.labels)
    if field == "due":
        return issue.due
    if field == "needs":
        return join_ids(issue.needs)
    return issue.own_value(field)


def wanted_value(change: Change) -> str:
    if change.field == "labels":
        return ", ".join(change.names)
    if change.field == "needs":
        return join_ids(change.ids)
    return change.text


def depends_on(store: Store, start: int, target: int) -> bool:
    """Whether start is target or needs it, directly or through others."""
    seen: set[int] = set()
    waiting: list[int] = [start]
    while len(waiting) > 0:
        number = waiting.pop()
        if number == target:
            return True
        if number in seen or not store.find(number):
            continue
        seen.add(number)
        for needed in store.issue(number).needs:
            waiting.append(needed)
    return False


def can_go(project: Project, old: str, wanted: str) -> bool:
    """Whether the steps of the project allow this way."""
    steps = project.steps
    if old == "open":
        return wanted == steps[0] or wanted == "dropped"
    if old == "done" or old == "dropped":
        return wanted == "open"
    position = steps.index(old)
    if wanted == "open" or wanted == "dropped":
        return True
    if wanted == "done":
        return position == len(steps) - 1
    place = steps.index(wanted)
    return place <= position + 1 and place != position


def check_status(store: Store, issue: Issue, wanted: str, by: str) -> None:
    name = "#" + str(issue.number)
    if not can_go(store.project, issue.status, wanted):
        raise Refused(name + " cannot go from " + issue.status + " to " + wanted)
    if wanted == "done":
        waits = store.open_needs(issue)
        if len(waits) > 0:
            raise Refused(name + " waits for " + ", ".join(waits))
        if len(store.project.steps) >= 2 and by == issue.owner:
            raise Refused(name + " has to be finished by somebody else than " + by)


def apply_change(store: Store, issue: Issue, change: Change, by: str) -> None:
    """Checks the reasons of the field and sets it."""
    field = change.field
    if field == "title":
        issue.title = change.text
    elif field == "priority":
        issue.priority = int(change.text)
    elif field == "owner":
        if change.text != "":
            check_person(store, change.text)
        issue.owner = change.text
    elif field == "labels":
        check_labels(store, change.names)
        issue.labels = change.names
    elif field == "due":
        check_due(change.text, issue.created())
        issue.due = change.text
    elif field == "status":
        check_status(store, issue, change.text, by)
        issue.status = change.text
    elif field != "needs":
        if change.text != "":
            issue.extra[field] = change.text
        else:
            del issue.extra[field]
    else:
        for number in change.ids:
            if not store.find(number):
                raise Refused("no issue " + str(number))
        for number in change.ids:
            if depends_on(store, number, issue.number):
                raise Refused("#" + str(issue.number) + " would need itself")
        issue.needs = change.ids


def shifted_priority(issue: Issue, change: Change) -> str:
    step = int(change.text)
    if change.operator == "-=":
        step = -step
    return str(min(5, max(1, issue.priority + step)))


def shifted_due(issue: Issue, change: Change) -> str:
    if issue.due == "":
        raise Refused("#" + str(issue.number) + " has no due date")
    days = int(change.text)
    if change.operator == "-=":
        days = -days
    return add_days(issue.due, days)


def own_change(store: Store, change: Change) -> Change:
    """The reasons of an own field; a text is tidied."""
    position = store.project.find_field(change.field)
    if position < 0:
        raise Refused("unknown field " + change.field)
    own = store.project.fields[position]
    value = change.text
    if own.kind == "text":
        value = normalize_text(value)
    if value != "" and not fits(own, value):
        raise Refused(change.field + " cannot be " + change.text)
    return Change(change.field, "=", value, [], [])


def full_change(store: Store, issue: Issue, change: Change) -> Change:
    """What is to be done at this moment: a change with `=` and a checked value."""
    if change.field not in SET_FIELDS:
        return own_change(store, change)
    if change.field == "status" and change.text not in store.project.statuses():
        raise Refused("unknown status " + change.text)
    if change.operator == "=":
        return change
    full = Change(change.field, "=", "", [], [])
    if change.field == "priority":
        full.text = shifted_priority(issue, change)
    elif change.field == "due":
        full.text = shifted_due(issue, change)
    elif change.field == "labels":
        if change.operator == "+=":
            full.names = unique_names(issue.labels + change.names)
        else:
            full.names = [name for name in issue.labels if name not in change.names]
    else:
        if change.operator == "+=":
            full.ids = unique_ids(issue.needs + change.ids)
        else:
            full.ids = [number for number in issue.needs if number not in change.ids]
    return full
