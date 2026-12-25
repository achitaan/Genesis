"""The project and its issues."""

from dataclasses import dataclass, field

from custom import CustomField
from forms import CLOSED_STATUSES, NONE
from times import parse_time
from workflow import DEFAULT_STEPS, statuses


WORK_START = "worked "  # how the text of an event with work begins


@dataclass
class Event:
    day: str
    person: str
    text: str

    def is_work(self) -> bool:
        return self.text.startswith(WORK_START)

    def minutes(self) -> int | None:
        """The time of an event with work, 0 of any other; None if it is broken."""
        if not self.is_work():
            return 0
        time, colon, note = self.text[len(WORK_START) :].partition(": ")
        return None if colon and not note else parse_time(time)


@dataclass
class Issue:
    number: int
    title: str
    status: str
    priority: int
    owner: str  # empty for nobody
    labels: list[str]
    needs: list[int]
    events: list[Event]
    due: str = ""  # empty without a due date
    custom: dict[str, str] = field(default_factory=dict)  # own fields with a value
    archived: bool = False  # whether its file is in the archive

    def is_closed(self) -> bool:
        return self.status in CLOSED_STATUSES

    def created(self) -> str:
        return self.events[0].day

    def updated(self) -> str:
        return self.events[-1].day

    def minutes(self) -> int:
        """The time worked on the issue."""
        return sum(event.minutes() for event in self.events)

    def owner_or_none(self) -> str:
        return self.owner or NONE

    def labels_or_none(self) -> list[str]:
        return self.labels or [NONE]


@dataclass
class Project:
    name: str
    people: list[str]
    labels: list[str]
    issues: list[Issue]  # issue number N at index N - 1
    fields: list[CustomField] = field(default_factory=list)  # its own fields
    steps: list[str] = field(default_factory=lambda: list(DEFAULT_STEPS))

    def statuses(self) -> list[str]:
        return statuses(self.steps)

    def own_field(self, name: str) -> CustomField | None:
        return next((own for own in self.fields if own.name == name), None)

    def has_issue(self, number: int) -> bool:
        return 1 <= number <= len(self.issues)

    def issue(self, number: int) -> Issue:
        return self.issues[number - 1]

    def open_needs(self, issue: Issue) -> list[int]:
        """The issues it needs that are not closed."""
        return [number for number in issue.needs if not self.issue(number).is_closed()]

    def needed_by(self, issue: Issue) -> list[int]:
        """The issues that need this one directly."""
        return [other.number for other in self.issues if issue.number in other.needs]

    def leads_to(self, starts: list[int], goal: int) -> bool:
        """Whether the goal is one of the starts or needed by them in any way."""
        seen: set[int] = set()
        waiting = list(starts)
        while waiting:
            number = waiting.pop()
            if number == goal:
                return True
            if number not in seen:
                seen.add(number)
                waiting.extend(self.issue(number).needs)
        return False


def join_numbers(numbers: list[int]) -> str:
    """`2, 5`, as in the files."""
    return ", ".join([str(number) for number in numbers])


def join_ids(numbers: list[int]) -> str:
    """`#2, #5`, as in messages and reports."""
    return ", ".join([f"#{number}" for number in numbers])
