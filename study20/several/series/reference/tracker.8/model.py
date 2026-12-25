"""The project with its issues, and the rules for changing them."""

from dataclasses import dataclass, field
from datetime import date, timedelta

from errors import refused
from values import DEFAULT_STEPS, FIELDS, minutes, show_or_none

WORKED = "worked "
DAY_LIMIT = 24 * 60
CLOSED = ("done", "dropped")


@dataclass
class Event:
    day: str
    person: str
    text: str

    @property
    def minutes(self):
        """The time of an event with work, 0 for others."""
        if not self.text.startswith(WORKED):
            return 0
        return minutes(self.text[len(WORKED):].partition(": ")[0])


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
    own: dict = field(default_factory=dict)       # own field: value, only if it has one
    events: list = field(default_factory=list)
    archived: bool = False

    @property
    def closed(self):
        return self.status in CLOSED

    @property
    def created(self):
        return self.events[0].day

    @property
    def updated(self):
        return self.events[-1].day

    @property
    def minutes(self):
        return sum(event.minutes for event in self.events)


def ids(numbers):
    return ", ".join(f"#{number}" for number in numbers)


class Project:
    def __init__(self, name, people, labels):
        self.name = name
        self.people = people
        self.labels = labels
        self.steps = DEFAULT_STEPS
        self.fields = {}
        self.issues = {}

    @property
    def statuses(self):
        return ["open", *self.steps, *CLOSED]

    def next_statuses(self, status):
        """Where an issue may go from this status."""
        if status in CLOSED:
            return ["open"]
        way = ["open", *self.steps, "done"]
        place = way.index(status)
        return [*way[:place], way[place + 1], "dropped"]

    def set_steps(self, steps):
        """Returns whether the steps are other than before."""
        if steps == self.steps:
            return False
        self.steps = steps
        for issue in self.issues.values():
            if issue.status not in self.statuses:
                raise refused(f"#{issue.id} is {issue.status}")
        return True

    def check_status(self, status):
        if status not in self.statuses:
            raise refused(f"unknown status {status}")

    def issue(self, number):
        if number not in self.issues:
            raise refused(f"no issue {number}")
        return self.issues[number]

    def open_needs(self, issue):
        return [number for number in issue.needs if not self.issues[number].closed]

    def needed_by(self, issue):
        return [other.id for other in self.issues.values() if issue.id in other.needs]

    def to_archive(self, day):
        """The issues that can be archived because they were closed before this day."""
        needed = {number for issue in self.issues.values() if not issue.closed
                  for number in issue.needs}
        return [issue for issue in self.issues.values() if issue.closed and not issue.archived
                and issue.updated < day and issue.id not in needed]

    def in_archive(self, number):
        issue = self.issue(number)
        if not issue.archived:
            raise refused(f"#{number} is not archived")
        return issue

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

    def add_field(self, own):
        if own.name in self.fields:
            raise refused(f"field {own.name} exists")
        self.fields[own.name] = own

    def field(self, name):
        if name not in self.fields:
            raise refused(f"unknown field {name}")
        return self.fields[name]

    def read_own(self, name, raw):
        """The value for an own field from what was typed, None for no value."""
        own = self.field(name)
        try:
            return own.read(raw)
        except ValueError:
            raise refused(f"{name} cannot be {raw}")

    def set_own(self, issue, name, value):
        given = {**issue.own, name: value}
        issue.own = {key: given[key] for key in self.fields if given.get(key) is not None}

    def own_values(self, issue):
        """(name, value or an empty text) for every own field."""
        return [(name, issue.own.get(name, "")) for name in self.fields]

    def add(self, day, person, title, priority, owner, due, labels, own):
        self.check_person(person)
        self.check_person(owner)
        self.check_labels(labels)
        self.check_due(due, day)
        issue = Issue(len(self.issues) + 1, title, "open", priority, owner, due, labels)
        for name, raw in own:
            self.set_own(issue, name, self.read_own(name, raw))
        issue.events.append(Event(day, person, "opened"))
        self.issues[issue.id] = issue
        return issue

    def touch(self, number, day, person):
        """The issue, if this person may record something on this day."""
        issue = self.issue(number)
        if issue.archived:
            raise refused(f"#{number} is archived")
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

    def check_work(self, person, day, time):
        events = [event for other in self.issues.values() for event in other.events]
        spent = sum(event.minutes for event in events if (event.person, event.day) == (person, day))
        if spent + time > DAY_LIMIT:
            raise refused(f"{person} has more than 24h on {day}")

    def change(self, issue, name, sign, value, person):
        """Change one field; returns the text of the event, None if nothing changes."""
        if name not in FIELDS:
            return self._change_own(issue, name, self.read_own(name, value))
        if name == "status":
            self.check_status(value)
        old = getattr(issue, name)
        if sign:
            value = self._moved(issue, name, sign, value)
        if value == old:
            return None
        if name != "status":
            self._check_open(issue)
        check = getattr(self, f"_check_{name}", None)
        if check:
            check(issue, value, person)
        setattr(issue, name, value)
        return f"{name} {show_or_none(old)} -> {show_or_none(value)}"

    @staticmethod
    def _check_open(issue):
        if issue.closed:
            raise refused(f"#{issue.id} is {issue.status}")

    def _change_own(self, issue, name, value):
        old = issue.own.get(name)
        if value == old:
            return None
        self._check_open(issue)
        self.set_own(issue, name, value)
        old, value = ("none" if one is None else one for one in (old, value))
        return f"{name} {old} -> {value}"

    def _check_status(self, issue, value, person):
        if value not in self.next_statuses(issue.status):
            raise refused(f"#{issue.id} cannot go from {issue.status} to {value}")
        waiting = self.open_needs(issue)
        if value == "done" and waiting:
            raise refused(f"#{issue.id} waits for {ids(waiting)}")
        if value == "done" and len(self.steps) > 1 and person == issue.owner:
            raise refused(f"#{issue.id} has to be finished by somebody else than {person}")

    def _check_owner(self, issue, value, person):
        self.check_person(value)

    def _check_due(self, issue, value, person):
        self.check_due(value, issue.created)

    def _check_labels(self, issue, value, person):
        self.check_labels(value)

    def _check_needs(self, issue, value, person):
        reached, waiting = set(), [self.issue(number).id for number in value]
        while waiting:
            number = waiting.pop()
            if number not in reached:
                reached.add(number)
                waiting += self.issues[number].needs
        if issue.id in reached:
            raise refused(f"#{issue.id} would need itself")
