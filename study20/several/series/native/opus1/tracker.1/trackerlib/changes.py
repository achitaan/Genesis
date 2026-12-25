"""The commands that change the store, and their rules."""
from trackerlib import store
from trackerlib import values
from trackerlib.errors import refused
from trackerlib.model import Event
from trackerlib.model import Issue
from trackerlib.model import Project

TRANSITIONS = {
    "open": ["active", "dropped"],
    "active": ["open", "done", "dropped"],
    "done": ["open"],
    "dropped": ["open"],
}


class Assignment:
    """One FIELD=VALUE of `set`. Only the slot of its field is used."""

    def __init__(self, field):
        self.field = field
        self.text = ""
        self.names = []
        self.numbers = []

    def written(self):
        """The new value as the files write it."""
        if self.field == "labels":
            return ", ".join(self.names)
        if self.field == "needs":
            return values.number_list(self.numbers)
        return self.text


def check_person(project, person):
    if person not in project.people:
        raise refused("unknown person " + person)


def check_labels(project, labels):
    for label in labels:
        if label not in project.labels:
            raise refused("unknown label " + label)


def open_issue(project, number, person, day):
    """The issue that `set` or `say` may write to."""
    if not project.has_issue(number):
        raise refused("no issue " + str(number))
    check_person(project, person)
    issue = project.issue(number)
    if day < issue.updated():
        raise refused("#" + str(number) + " was changed on " + issue.updated())
    return issue


def check_status(project, issue, status):
    tag = "#" + str(issue.number)
    if status not in TRANSITIONS[issue.status]:
        raise refused(tag + " cannot go from " + issue.status + " to " + status)
    if status == "done":
        waiting = project.open_needs(issue.needs)
        if len(waiting) > 0:
            raise refused(tag + " waits for " + values.id_list(waiting))


def check_needs(project, issue, numbers):
    for number in numbers:
        if not project.has_issue(number):
            raise refused("no issue " + str(number))
    for number in numbers:
        if project.reaches(number, issue.number):
            raise refused("#" + str(issue.number) + " would need itself")


def check_due(due, created):
    if due != "" and due < created:
        raise refused("due " + due + " is before " + created)


def apply(project, issue, change):
    """Make one change in memory; returns the event text, or None."""
    old = issue.field_text(change.field)
    new = change.written()
    if old == new:
        return None
    if change.field != "status" and issue.is_closed():
        raise refused("#" + str(issue.number) + " is " + issue.status)
    if change.field == "title":
        issue.title = change.text
    elif change.field == "priority":
        issue.priority = int(change.text)
    elif change.field == "owner":
        if change.text != "":
            check_person(project, change.text)
        issue.owner = change.text
    elif change.field == "due":
        check_due(change.text, issue.created())
        issue.due = change.text
    elif change.field == "labels":
        check_labels(project, change.names)
        issue.labels = change.names
    elif change.field == "status":
        check_status(project, issue, change.text)
        issue.status = change.text
    else:
        check_needs(project, issue, change.numbers)
        issue.needs = change.numbers
    if old == "":
        old = "none"
    if new == "":
        new = "none"
    return change.field + " " + old + " -> " + new


def change_issue(folder, number, assignments, person, day):
    project = store.load(folder)
    issue = open_issue(project, number, person, day)
    events = []
    for change in assignments:
        text = apply(project, issue, change)
        if text is not None:
            issue.events.append(Event(day, person, text))
            events.append(text)
    if len(events) == 0:
        return ["no change"]
    store.save_issue(folder, issue)
    return ["#" + str(number) + " " + text for text in events]


def add_comment(folder, number, text, person, day):
    project = store.load(folder)
    issue = open_issue(project, number, person, day)
    issue.events.append(Event(day, person, "says " + text))
    store.save_issue(folder, issue)
    return ["#" + str(number) + " noted"]


def add_issue(folder, title, priority, owner, due, labels, person, day):
    project = store.load(folder)
    check_person(project, person)
    if owner != "":
        check_person(project, owner)
    check_labels(project, labels)
    check_due(due, day)
    issue = Issue(len(project.issues) + 1, title)
    issue.priority = priority
    issue.owner = owner
    issue.due = due
    issue.labels = labels
    issue.events.append(Event(day, person, "opened"))
    store.save_issue(folder, issue)
    return ["added #" + str(issue.number)]


def init_project(folder, name, people, labels):
    store.create_project(folder, Project(name, people, labels))
    return ["started " + name]
