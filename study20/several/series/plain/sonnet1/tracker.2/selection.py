"""Which events of a project happened, in their order."""

from dataclasses import dataclass

from model import Event, Issue


@dataclass
class Entry:
    """An event together with its issue."""

    issue: Issue
    event: Event


@dataclass
class Selection:
    """What of the events is wanted; an empty value or 0 keeps everything."""

    person: str = ""
    first_day: str = ""
    last_day: str = ""
    last: int = 0

    def _keeps(self, event: Event) -> bool:
        if self.person and event.person != self.person:
            return False
        if self.first_day and event.day < self.first_day:
            return False
        return not self.last_day or event.day <= self.last_day

    def entries(self, issues: list[Issue]) -> list[Entry]:
        """The entries of the issues, which come sorted by number."""
        result = [
            Entry(issue, event) for issue in issues for event in issue.events if self._keeps(event)
        ]
        # Sorting keeps the order of issues and files within a day.
        result.sort(key=lambda entry: entry.event.day)
        return result[-self.last :]
