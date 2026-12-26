"""The project with its issues, and the rules for changing them."""

from dataclasses import dataclass, field
from datetime import date, timedelta

from errors import refused
from values import show_or_none

CLOSED = ("done", "dropped")
NEXT = {
    "open": ("active", "dropped"),
    "active": ("open", "done", "dropped"),
    "done": ("open",),
    "dropped": ("open",),
}


@dataclass
class Event:
    day: str
    person: str
    text: str


@dataclass
class Issue:
    id: int
    title: str
    status: str = "open"
    priority: int = 3
    owner: str = ""
    due: str = ""
    labels: list = field(default_factory=list)
    needs: list = field(default_factory=list)
    events: list = field(default_factory=list)

    @property
    def closed(self):
        return self.status in CLOSED

    @property
    def created(self):
        return self.events[0].day

    @property
    def updated(self):
        return self.events[-1].day


def ids(numbers):
    return ", ".join(f"#{number}" for number in numbers)


class Project:
    def __init__(self, name, people, labels):
        self.name = name
        self.people = people
        self.labels = labels
        self.issues = {}

    def issue(self, number):
        if number not in self.issues:
            raise refused(f"no issue {number}")
        return self.issues[number]

    def open_needs(self, issue):
        return [number for number in issue.needs if not self.issues[number].closed]

    def needed_by(self, issue):
        return [other.id for other in self.issues.values() if issue.id in other.needs]

    def check_person(self, name):
        if name and name not in self.people:
            raise refused(f"unknown person {name}")

    def check_labels(self, labels):
        for label in labels:
            if label not in self.labels:
                raise refused(f"unknown label {label}")

    @staticmethod
    def check_due(due, created):
        if due and due < created:
            raise refused(f"due {due} is before {created}")

    def add(self, day, person, title, priority, owner, due, labels):
        self.check_person(person)
        self.check_person(owner)
        self.check_labels(labels)
        self.check_due(due, day)
        issue = Issue(len(self.issues) + 1, title, "open", priority, owner, due, labels)
        issue.events.append(Event(day, person, "opened"))
        self.issues[issue.id] = issue
        return issue

    def touch(self, number, day, person):
        """The issue, if this person may record something on this day."""
        issue = self.issue(number)
        self.check_person(person)
        if day < issue.updated:
            raise refused(f"#{number} was changed on {issue.updated}")
        return issue

    @staticmethod
    def _moved(issue, name, sign, step):
        """The new value of a field for `+=` and `-=`."""
        old = getattr(issue, name)
        if name == "priority":
            return min(old + step, 5) if sign == "+" else max(old - step, 1)
        if name == "due":
            if not old:
                raise refused(f"#{issue.id} has no due date")
            days = timedelta(step if sign == "+" else -step)
            return (date.fromisoformat(old) + days).isoformat()
        return sorted(set(old) | set(step) if sign == "+" else set(old) - set(step))

    def change(self, issue, name, sign, value):
        """Change one field; returns the text of the event, None if nothing changes."""
        old = getattr(issue, name)
        if sign:
            value = self._moved(issue, name, sign, value)
        if value == old:
            return None
        if name != "status" and issue.closed:
            raise refused(f"#{issue.id} is {issue.status}")
        check = getattr(self, f"_check_{name}", None)
        if check:
            check(issue, value)
        setattr(issue, name, value)
        return f"{name} {show_or_none(old)} -> {show_or_none(value)}"

    def _check_status(self, issue, value):
        if value not in NEXT[issue.status]:
            raise refused(f"#{issue.id} cannot go from {issue.status} to {value}")
        waiting = self.open_needs(issue)
        if value == "done" and waiting:
            raise refused(f"#{issue.id} waits for {ids(waiting)}")

    def _check_owner(self, issue, value):
        self.check_person(value)

    def _check_due(self, issue, value):
        self.check_due(value, issue.created)

    def _check_labels(self, issue, value):
        self.check_labels(value)

    def _check_needs(self, issue, value):
        reached, waiting = set(), [self.issue(number).id for number in value]
        while waiting:
            number = waiting.pop()
            if number not in reached:
                reached.add(number)
                waiting += self.issues[number].needs
        if issue.id in reached:
            raise refused(f"#{issue.id} would need itself")
