"""The rules for adding and changing issues."""
from .errors import Refused
from .model import Event, Issue, join_list, reaches

_MOVES = {
    "open": ("active", "dropped"),
    "active": ("open", "done", "dropped"),
    "done": ("open",),
    "dropped": ("open",),
}


def check_person(project, person):
    if person not in project.people:
        raise Refused("unknown person " + person)


def check_labels(project, labels):
    for label in labels:
        if label not in project.labels:
            raise Refused("unknown label " + label)


def find_issue(store, number):
    if number not in store.issues:
        raise Refused("no issue %d" % number)
    return store.issues[number]


def open_issue(store, title, by, day, priority, owner, labels):
    check_person(store.project, by)
    if owner:
        check_person(store.project, owner)
    check_labels(store.project, labels)
    return Issue(max(store.issues, default=0) + 1, title, priority=priority,
                 owner=owner, labels=labels,
                 events=[Event(day, by, "opened")])


def changeable_issue(store, number, by, day):
    issue = find_issue(store, number)
    check_person(store.project, by)
    if day < issue.updated:
        raise Refused("#%d was changed on %s" % (number, issue.updated))
    return issue


def _check_status(store, issue, new):
    if new not in _MOVES[issue.status]:
        raise Refused("#%d cannot go from %s to %s"
                      % (issue.id, issue.status, new))
    if new == "done":
        waiting = [n for n in issue.needs
                   if n in store.issues and not store.issues[n].closed]
        if waiting:
            raise Refused("#%d waits for %s" % (
                issue.id, join_list("#%d" % n for n in waiting)))


def _check_needs(store, issue, needs):
    for number in needs:
        find_issue(store, number)
    if any(reaches(number, issue.id, store.issues) for number in needs):
        raise Refused("#%d would need itself" % issue.id)


def _check_field(store, issue, name, new):
    if name == "status":
        _check_status(store, issue, new)
    elif name == "owner" and new:
        check_person(store.project, new)
    elif name == "labels":
        check_labels(store.project, new)
    elif name == "needs":
        _check_needs(store, issue, new)


def _shown(value):
    if isinstance(value, list):
        return join_list(value, "none")
    return "none" if value == "" else str(value)


def change(store, issue, assignments):
    """Apply (field, value) pairs; returns the events' texts."""
    done = []
    for name, new in assignments:
        old = getattr(issue, name)
        if old == new:
            continue
        if name != "status" and issue.closed:
            raise Refused("#%d is %s" % (issue.id, issue.status))
        _check_field(store, issue, name, new)
        setattr(issue, name, new)
        done.append("%s %s -> %s" % (name, _shown(old), _shown(new)))
    return done
