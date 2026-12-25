"""An issue and its history."""

from dataclasses import dataclass, field
from typing import NamedTuple

from values import DONE, DROPPED, NOBODY, OPEN


class Event(NamedTuple):
    day: str
    person: str
    text: str


@dataclass
class Issue:
    id: int
    title: str
    priority: int
    owner: str = NOBODY
    labels: list = field(default_factory=list)
    needs: list = field(default_factory=list)
    status: str = OPEN
    events: list = field(default_factory=list)

    @property
    def is_closed(self):
        return self.status in (DONE, DROPPED)

    @property
    def created(self):
        return self.events[0].day

    @property
    def updated(self):
        return self.events[-1].day
