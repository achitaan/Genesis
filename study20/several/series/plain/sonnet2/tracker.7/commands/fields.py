"""The fields of `set`: their values, the new value of a change and its rules."""
from commands.checks import (Refused, check_due, check_labels, check_person,
                             check_status_name)
from model.dates import add_days
from model.custom import FieldDef
from model.issue import Issue, join_ids
from model.store import Store
from request import SET_FIELDS, Change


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
    if field == "due":
        return issue.due
    if field == "labels":
        return ", ".join(issue.labels)
    return join_ids(issue.needs)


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


def next_statuses(steps: list[str], old: str) -> list[str]:
    """The statuses that can follow `old`."""
    if old == "open":
        return [steps[0], "dropped"]
    if old not in steps:
        return ["open"]
    place = steps.index(old)
    following = steps[place + 1] if place + 1 < len(steps) else "done"
    return steps[:place] + [following, "open", "dropped"]


def check_status(store: Store, issue: Issue, wanted: str, by: str) -> None:
    name = "#" + str(issue.number)
    old = issue.status
    if wanted not in next_statuses(store.project.steps, old):
        raise Refused(name + " cannot go from " + old + " to " + wanted)
    if wanted == "done":
        waits: list[str] = []
        for number in issue.needs:
            if store.find(number) and not store.issue(number).closed():
                waits.append("#" + str(number))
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
    else:
        for number in change.ids:
            if not store.find(number):
                raise Refused("no issue " + str(number))
        for number in change.ids:
            if depends_on(store, number, issue.number):
                raise Refused("#" + str(issue.number) + " would need itself")
        issue.needs = change.ids


def resolve(issue: Issue, change: Change) -> Change:
    """The same change written with `=`, worked out from the present value."""
    if change.operator == "=":
        return change
    sign = 1 if change.operator == "+=" else -1
    result = Change(change.field, "=", "", [], [])
    if change.field == "labels":
        result.names = sorted(combine(set(issue.labels), set(change.names), sign))
    elif change.field == "needs":
        result.ids = sorted(combine(set(issue.needs), set(change.ids), sign))
    elif change.field == "priority":
        result.text = str(min(5, max(1, issue.priority + sign * int(change.text))))
    else:
        if issue.due == "":
            raise Refused("#" + str(issue.number) + " has no due date")
        result.text = add_days(issue.due, sign * int(change.text))
    return result


def combine(old: set, parts: set, sign: int) -> set:
    return old | parts if sign > 0 else old - parts


def own_value(store: Store, change: Change) -> tuple[FieldDef, str]:
    """The reasons that come before step 1 of a change of an own field."""
    definition = store.project.find_field(change.field)
    if definition is None:
        raise Refused("unknown field " + change.field)
    value = definition.tidy(change.text)
    if value != "" and not definition.fits(value):
        raise Refused(change.field + " cannot be " + change.text)
    return definition, value


def check_open(issue: Issue) -> None:
    if issue.closed():
        raise Refused("#" + str(issue.number) + " is " + issue.status)


def event_text(field: str, old: str, new: str) -> str:
    return field + " " + shown(old) + " -> " + shown(new)


def put_value(issue: Issue, name: str, value: str) -> None:
    """Sets or, for an empty value, removes the value of an own field."""
    if value == "":
        issue.values.pop(name, None)
    else:
        issue.values[name] = value


def change_own_field(store: Store, issue: Issue, change: Change) -> str:
    definition, value = own_value(store, change)
    old = issue.values.get(definition.name, "")
    if old == value:
        return ""
    check_open(issue)
    put_value(issue, definition.name, value)
    return event_text(definition.name, old, value)


def change_field(store: Store, issue: Issue, change: Change, by: str) -> str:
    """Steps 1 to 3 for one change; the text of its event, or empty if none."""
    if change.field not in SET_FIELDS:
        return change_own_field(store, issue, change)
    if change.field == "status":
        check_status_name(store, change.text)
    change = resolve(issue, change)
    old = current_value(issue, change.field)
    new_value = wanted_value(change)
    if old == new_value:
        return ""
    if change.field != "status":
        check_open(issue)
    apply_change(store, issue, change, by)
    return event_text(change.field, old, new_value)
