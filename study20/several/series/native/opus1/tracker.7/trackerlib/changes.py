"""The commands that change the store, and their rules."""
from trackerlib import store
from trackerlib import values
from trackerlib.assignments import in_full
from trackerlib.assignments import own_in_full
from trackerlib.errors import refused
from trackerlib.model import Event
from trackerlib.model import Issue
from trackerlib.model import Project
from trackerlib.worktime import time_text
from trackerlib.worktime import work_event

DAY_MINUTES = 24 * 60


def check_person(project, person):
    if person not in project.people:
        raise refused("unknown person " + person)


def check_labels(project, labels):
    for label in labels:
        if label not in project.labels:
            raise refused("unknown label " + label)


def open_issue(project, number, person, day):
    """The issue that `set`, `say` or `work` may write to."""
    if not project.has_issue(number):
        raise refused("no issue " + str(number))
    check_person(project, person)
    issue = project.issue(number)
    if day < issue.updated():
        raise refused("#" + str(number) + " was changed on " + issue.updated())
    return issue


def ways_from(project, status):
    """The statuses to which an issue can go from `status`."""
    steps = project.steps
    if status == "open":
        return [steps[0], "dropped"]
    if status not in steps:
        return ["open"]
    place = steps.index(status)
    following = steps[place + 1] if place + 1 < len(steps) else "done"
    return ["open"] + steps[:place] + [following, "dropped"]


def check_status(project, issue, status, person):
    tag = "#" + str(issue.number)
    if status not in ways_from(project, issue.status):
        raise refused(tag + " cannot go from " + issue.status + " to " + status)
    if status == "done":
        waiting = project.open_needs(issue.needs)
        if len(waiting) > 0:
            raise refused(tag + " waits for " + values.id_list(waiting))
        if len(project.steps) > 1 and issue.owner == person:
            raise refused(tag + " has to be finished by somebody else than " + person)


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


def apply(project, issue, change, person):
    """Make one change of a person in memory; returns the event text, or None."""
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
        check_status(project, issue, change.text, person)
        issue.status = change.text
    elif change.field == "needs":
        check_needs(project, issue, change.numbers)
        issue.needs = change.numbers
    else:
        issue.set_own(change.field, change.text)
    if old == "":
        old = "none"
    if new == "":
        new = "none"
    return change.field + " " + old + " -> " + new


def change_issues(folder, numbers, assignments, person, day):
    """Make the changes in each issue; nothing is written if one is refused."""
    project = store.load(folder)
    changed = []
    lines = []
    for number in numbers:
        issue = open_issue(project, number, person, day)
        count = len(issue.events)
        for assignment in assignments:
            text = apply(project, issue, in_full(assignment, project, issue), person)
            if text is not None:
                issue.events.append(Event(day, person, text))
                lines.append("#" + str(number) + " " + text)
        if len(issue.events) > count:
            changed.append(issue)
    if len(lines) == 0:
        return ["no change"]
    store.save_issues(folder, project, changed)
    return lines


def add_comment(folder, numbers, text, person, day):
    project = store.load(folder)
    issues = []
    for number in numbers:
        issue = open_issue(project, number, person, day)
        issue.events.append(Event(day, person, "says " + text))
        issues.append(issue)
    store.save_issues(folder, project, issues)
    return ["#" + str(number) + " noted" for number in numbers]


def add_work(folder, number, minutes, text, person, day):
    project = store.load(folder)
    issue = open_issue(project, number, person, day)
    tag = "#" + str(number)
    if project.minutes_on(person, day) + minutes > DAY_MINUTES:
        raise refused(person + " has more than 24h on " + day)
    lines = []
    if issue.status == "open":
        begun = "status open -> " + project.steps[0]
        issue.status = project.steps[0]
        issue.events.append(Event(day, person, begun))
        lines.append(tag + " " + begun)
    issue.events.append(Event(day, person, work_event(minutes, text)))
    store.save_issue(folder, project, issue)
    lines.append(tag + " worked " + time_text(minutes) + ", " + time_text(issue.worked()) + " in all")
    return lines


def add_issue(folder, title, priority, owner, due, labels, own_values, person, day):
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
    for assignment in own_values:
        full = own_in_full(assignment, project)
        issue.set_own(full.field, full.text)
    issue.events.append(Event(day, person, "opened"))
    store.save_issue(folder, project, issue)
    return ["added #" + str(issue.number)]


def init_project(folder, name, people, labels):
    store.create_project(folder, Project(name, people, labels))
    return ["started " + name]


def add_field(folder, field):
    project = store.load(folder)
    if project.field(field.name) is not None:
        raise refused("field " + field.name + " exists")
    project.fields.append(field)
    store.save_project(folder, project)
    return ["added field " + field.name]


def set_steps(folder, steps):
    project = store.load(folder)
    if steps == project.steps:
        return ["no change"]
    project.steps = steps
    statuses = project.statuses()
    for issue in project.issues:
        if issue.status not in statuses:
            raise refused("#" + str(issue.number) + " is " + issue.status)
    store.save_project(folder, project)
    return ["steps " + " -> ".join(["open"] + steps + ["done"])]
