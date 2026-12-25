"""The commands that change the store, and their rules."""
from trackerlib import store
from trackerlib import values
from trackerlib import worktime
from trackerlib.assignments import Assignment
from trackerlib.errors import refused
from trackerlib.model import Event
from trackerlib.model import Issue
from trackerlib.model import Project
from trackerlib.workflow import FIRST
from trackerlib.workflow import Workflow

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


def check_due(due, created):
    if due != "" and due < created:
        raise refused("due " + due + " is before " + created)


def check_status(project, issue, status, person):
    tag = "#" + str(issue.number)
    if not project.workflow.allows(issue.status, status):
        raise refused(tag + " cannot go from " + issue.status + " to " + status)
    if status == "done":
        waiting = project.open_needs(issue.needs)
        if len(waiting) > 0:
            raise refused(tag + " waits for " + values.id_list(waiting))
        if project.workflow.needs_second_person() and issue.owner == person:
            raise refused(tag + " has to be finished by somebody else than " + person)


def check_needs(project, issue, numbers):
    for number in numbers:
        if not project.has_issue(number):
            raise refused("no issue " + str(number))
    for number in numbers:
        if project.reaches(number, issue.number):
            raise refused("#" + str(issue.number) + " would need itself")


def apply(project, issue, change, person):
    """Make one change of `person` in memory; returns the event text, or None."""
    if change.field == "status":
        project.check_status(change.text)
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


def change_issues(folder, numbers, changes, person, day):
    """`set`: nothing is written unless all changes of all issues are allowed."""
    project = store.load(folder)
    changed = []
    lines = []
    for number in numbers:
        issue = open_issue(project, number, person, day)
        events = []
        for change in changes:
            text = apply(project, issue, change.resolved(project, issue), person)
            if text is not None:
                events.append(Event(day, person, text))
        if len(events) > 0:
            issue.events.extend(events)
            changed.append(issue)
            lines.extend(["#" + str(number) + " " + event.text for event in events])
    for issue in changed:
        store.save_issue(folder, project, issue)
    return lines if len(lines) > 0 else ["no change"]


def add_comments(folder, numbers, text, person, day):
    project = store.load(folder)
    issues = [open_issue(project, number, person, day) for number in numbers]
    for issue in issues:
        issue.events.append(Event(day, person, "says " + text))
        store.save_issue(folder, project, issue)
    return ["#" + str(number) + " noted" for number in numbers]


def add_work(folder, number, minutes, comment, person, day):
    project = store.load(folder)
    issue = open_issue(project, number, person, day)
    if project.minutes_of(person, day) + minutes > DAY_MINUTES:
        raise refused(person + " has more than 24h on " + day)
    lines = []
    if issue.status == FIRST:
        begin = Assignment("status")
        begin.text = project.workflow.steps[0]
        text = apply(project, issue, begin, person)
        issue.events.append(Event(day, person, text))
        lines.append("#" + str(number) + " " + text)
    issue.events.append(Event(day, person, worktime.event_text(minutes, comment)))
    store.save_issue(folder, project, issue)
    lines.append("#" + str(number) + " worked " + worktime.time_text(minutes) + ", "
                 + worktime.time_text(issue.minutes()) + " in all")
    return lines


def add_issue(folder, title, priority, owner, due, labels, own, person, day):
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
    for assignment in own:
        change = assignment.resolved(project, issue)
        issue.set_own(change.field, change.text)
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
    if steps == project.workflow.steps:
        return ["no change"]
    workflow = Workflow(steps)
    for issue in project.issues:
        if issue.status not in workflow.statuses:
            raise refused("#" + str(issue.number) + " is " + issue.status)
    project.workflow = workflow
    store.save_project(folder, project)
    return ["steps " + workflow.text()]
