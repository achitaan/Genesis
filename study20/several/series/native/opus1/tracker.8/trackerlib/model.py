"""Issues and the project that holds them."""
from trackerlib import values
from trackerlib.errors import refused
from trackerlib.worktime import event_minutes

# The fields that every issue has, in the order of its file.
FIELDS = ["title", "status", "priority", "owner", "due", "labels", "needs"]

# The steps between open and done of a project that has not set any.
DEFAULT_STEPS = ["active"]


class Event:
    def __init__(self, day, person, text):
        self.day = day
        self.person = person
        self.text = text
        self.minutes = event_minutes(text)  # 0 without work, -1 for a wrong form

    def line(self):
        return self.day + " " + self.person + ": " + self.text


class Issue:
    def __init__(self, number, title):
        self.number = number
        self.title = title
        self.status = "open"
        self.priority = 3
        self.owner = ""
        self.due = ""
        self.labels = []
        self.needs = []
        self.own = {}  # the values of the own fields that have one
        self.events = []
        self.archived = False

    def created(self):
        return self.events[0].day

    def updated(self):
        return self.events[-1].day

    def worked(self):
        """The minutes of all work on the issue."""
        return sum([event.minutes for event in self.events])

    def is_closed(self):
        return self.status == "done" or self.status == "dropped"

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
        """Set an own field; an empty value takes it away."""
        if value != "":
            self.own[name] = value
        elif name in self.own:
            del self.own[name]


class Project:
    def __init__(self, name, people, labels):
        self.name = name
        self.people = people
        self.labels = labels
        self.steps = DEFAULT_STEPS
        self.fields = []
        self.issues = []

    def statuses(self):
        """All statuses that an issue can have, in their order."""
        return ["open"] + self.steps + ["done", "dropped"]

    def check_status_name(self, status):
        """A command that names another status is refused."""
        if status not in self.statuses():
            raise refused("unknown status " + status)

    def field(self, name):
        """The own field of this name, or None."""
        for field in self.fields:
            if field.name == name:
                return field
        return None

    def own_field(self, name):
        """The own field of this name; a command that needs another one is refused."""
        field = self.field(name)
        if field is None:
            raise refused("unknown field " + name)
        return field

    def has_issue(self, number):
        return number >= 1 and number <= len(self.issues)

    def check_issue(self, number):
        """A command that names an issue that does not exist is refused."""
        if not self.has_issue(number):
            raise refused("no issue " + str(number))

    def issue(self, number):
        return self.issues[number - 1]

    def open_needs(self, numbers):
        """Those of the issues `numbers` that are not closed."""
        return [number for number in numbers
                if self.has_issue(number) and not self.issue(number).is_closed()]

    def minutes_on(self, person, day):
        """The minutes that a person has worked on all issues on one day."""
        total = 0
        for issue in self.issues:
            total += sum([event.minutes for event in issue.events if event.person == person and event.day == day])
        return total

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
