"""A project and its issues."""

from dataclasses import dataclass, field

from values import CLOSED, NOBODY


@dataclass
class Project:
    name: str
    people: list
    labels: list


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
    owner: str = NOBODY
    labels: list = field(default_factory=list)
    needs: list = field(default_factory=list)
    events: list = field(default_factory=list)

    @property
    def created(self):
        return self.events[0].day

    @property
    def updated(self):
        return self.events[-1].day

    @property
    def is_closed(self):
        return self.status in CLOSED


@dataclass
class Tracker:
    """Everything in a store; the issues are numbered from 1."""

    project: Project
    issues: list = field(default_factory=list)

    def has_issue(self, number):
        return 1 <= number <= len(self.issues)

    def issue(self, number):
        return self.issues[number - 1]

    def open_needs(self, issue):
        """The IDs of the needed issues that are not closed."""
        return [number for number in issue.needs if not self.issue(number).is_closed]

    def needed_by(self, issue):
        """The IDs of the issues that need this one directly."""
        return [other.id for other in self.issues if issue.id in other.needs]

    def leads_to(self, start, goal):
        """Whether one of the issues in start is goal or needs it somehow."""
        seen = set()
        waiting = list(start)
        while waiting:
            number = waiting.pop()
            if number == goal:
                return True
            if number not in seen:
                seen.add(number)
                waiting.extend(self.issue(number).needs)
        return False
