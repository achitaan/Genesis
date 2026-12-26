"""Projects, issues and events."""
from dataclasses import dataclass, field
from typing import List, NamedTuple

from .values import CLOSED


class Event(NamedTuple):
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
    labels: List[str] = field(default_factory=list)
    needs: List[int] = field(default_factory=list)
    events: List[Event] = field(default_factory=list)

    @property
    def created(self):
        return self.events[0].day

    @property
    def updated(self):
        return self.events[-1].day

    @property
    def closed(self):
        return self.status in CLOSED


@dataclass
class Project:
    name: str
    people: List[str]
    labels: List[str]


@dataclass
class Tracker:
    """A project with all its issues."""
    project: Project
    issues: dict  # id -> Issue, in order of the ids

    def blocked(self, issue):
        return any(not self.issues[n].closed for n in issue.needs if n in self.issues)

    def needed_by(self, issue):
        return [other.id for other in self.issues.values() if issue.id in other.needs]

    def reaches(self, start, goal):
        """Whether issue start is goal or needs it, directly or through others."""
        seen = set()
        pending = [start]
        while pending:
            number = pending.pop()
            if number == goal:
                return True
            if number not in seen and number in self.issues:
                seen.add(number)
                pending.extend(self.issues[number].needs)
        return False
