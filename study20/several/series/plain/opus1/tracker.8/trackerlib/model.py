"""Issues and the project that holds them."""
from trackerlib import values
from trackerlib import worktime
from trackerlib.errors import refused
from trackerlib.workflow import DEFAULT_STEPS
from trackerlib.workflow import FIRST
from trackerlib.workflow import Workflow
from trackerlib.workflow import is_closed


class Event:
    def __init__(self, day, person, text):
        self.day = day
        self.person = person
        self.text = text

    def line(self):
        return self.day + " " + self.person + ": " + self.text

    def minutes(self):
        return worktime.event_minutes(self.text)


class Issue:
    def __init__(self, number, title):
        self.number = number
        self.title = title
        self.archived = False
        self.status = FIRST
        self.priority = 3
        self.owner = ""
        self.due = ""
        self.labels = []
        self.needs = []
        self.own = {}  # the values of the project's own fields, without empty ones
        self.events = []

    def created(self):
        return self.events[0].day

    def updated(self):
        return self.events[-1].day

    def minutes(self):
        """The recorded work of all events."""
        return sum([event.minutes() for event in self.events])

    def is_closed(self):
        return is_closed(self.status)

    def field_text(self, name):
        """A field as the files write it."""
        if name == "title":
            return self.title
        if name == "status":
            return self.status
        if name == "priority":
            return str(self.priority)
        if name == "owner":
            return self.owner
        if name == "due":
            return self.due
        if name == "labels":
            return ", ".join(self.labels)
        if name == "needs":
            return values.number_list(self.needs)
        return self.own.get(name, "")

    def set_own(self, name, value):
        if value == "":
            self.own.pop(name, None)
        else:
            self.own[name] = value


class Project:
    def __init__(self, name, people, labels):
        self.name = name
        self.people = people
        self.labels = labels
        self.workflow = Workflow(DEFAULT_STEPS)
        self.fields = []
        self.issues = []

    def field(self, name):
        """The own field with this name, or None."""
        for field in self.fields:
            if field.name == name:
                return field
        return None

    def known_field(self, name):
        field = self.field(name)
        if field is None:
            raise refused("unknown field " + name)
        return field

    def check_status(self, status):
        if status not in self.workflow.statuses:
            raise refused("unknown status " + status)

    def has_issue(self, number):
        return number >= 1 and number <= len(self.issues)

    def check_issue(self, number):
        if not self.has_issue(number):
            raise refused("no issue " + str(number))

    def issue(self, number):
        return self.issues[number - 1]

    def minutes_of(self, person, day):
        """The work of a person in all issues on one day."""
        return sum([event.minutes() for issue in self.issues for event in issue.events
                    if event.person == person and event.day == day])

    def open_needs(self, numbers):
        """Those of the issues `numbers` that are not closed."""
        return [number for number in numbers
                if self.has_issue(number) and not self.issue(number).is_closed()]

    def is_blocked(self, issue):
        return len(self.open_needs(issue.needs)) > 0

    def needed_by(self, number):
        return [issue.number for issue in self.issues if number in issue.needs]

    def reaches(self, start, goal):
        """Whether issue `start` is `goal` or needs it, maybe through others."""
        seen = set()
        todo = [start]
        while len(todo) > 0:
            current = todo.pop()
            if current == goal:
                return True
            if current in seen or not self.has_issue(current):
                continue
            seen.add(current)
            todo.extend(self.issue(current).needs)
        return False
