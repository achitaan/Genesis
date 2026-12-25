"""Projects, issues and events."""
from dataclasses import dataclass, field

from .values import CLOSED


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
    owner: str = ""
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


def is_blocked(issue, issues):
    """Whether something it needs is not closed; issues is {id: Issue}."""
    return any(not issues[n].closed for n in issue.needs if n in issues)


def needed_by(issue, issues):
    return sorted(i.id for i in issues.values() if issue.id in i.needs)


def reaches(start, target, issues):
    """Whether start is target or needs it, directly or through others."""
    pending, seen = [start], set()
    while pending:
        current = pending.pop()
        if current == target:
            return True
        if current not in seen and current in issues:
            seen.add(current)
            pending.extend(issues[current].needs)
    return False


def join_list(items, empty=""):
    return ", ".join(str(item) for item in items) or empty
