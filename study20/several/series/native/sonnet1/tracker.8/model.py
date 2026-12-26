"""The project and its issues."""

from dataclasses import dataclass

from fields import OwnField
from forms import NONE
from workflow import CLOSED_STATUSES, statuses_with
from worktime import minutes_of_event


@dataclass
class Event:
    day: str
    person: str
    text: str


@dataclass
class Issue:
    number: int
    title: str
    status: str
    priority: int
    owner: str  # empty for nobody
    due: str  # empty without a due date
    labels: list[str]
    needs: list[int]
    events: list[Event]
    values: dict[str, str]  # of the own fields that have one
    archived: bool

    def is_closed(self) -> bool:
        return self.status in CLOSED_STATUSES

    def created(self) -> str:
        return self.events[0].day

    def updated(self) -> str:
        return self.events[-1].day

    def minutes(self) -> int:
        """The time of work spent on it."""
        return sum([minutes_of_event(event.text) for event in self.events])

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
    fields: list[OwnField]  # in the order in which they were added
    steps: list[str]  # the statuses between open and done

    def statuses(self) -> list[str]:
        return statuses_with(self.steps)

    def has_issue(self, number: int) -> bool:
        return 1 <= number <= len(self.issues)

    def issue(self, number: int) -> Issue:
        return self.issues[number - 1]

    def has_field(self, name: str) -> bool:
        return any(field.name == name for field in self.fields)

    def field(self, name: str) -> OwnField:
        """The own field with this name, which the project has."""
        return [field for field in self.fields if field.name == name][0]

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
