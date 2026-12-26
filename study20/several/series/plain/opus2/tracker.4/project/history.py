"""The events of several issues in one sequence."""

from project.issue import Event, Issue


class Entry:
    """An event together with its issue."""

    def __init__(self, issue: Issue, event: Event) -> None:
        self.issue = issue
        self.event = event


class EventFilter:
    """Which events are wanted; an empty text or 0 does not restrict them."""

    def __init__(self) -> None:
        self.person = ""
        self.first_day = ""
        self.last_day = ""
        self.last = 0  # how many at most, counted from the end

    def is_contradictory(self) -> bool:
        return self.last_day != "" and self.first_day > self.last_day

    def accepts(self, event: Event) -> bool:
        if self.person != "" and event.person != self.person:
            return False
        if self.last_day != "" and event.day > self.last_day:
            return False
        return event.day >= self.first_day


def select_events(issues: list[Issue], wanted: EventFilter) -> list[Entry]:
    """The wanted events by day; the issues are in the order of their numbers."""
    entries: list[Entry] = []
    for issue in issues:
        for event in issue.events:
            if wanted.accepts(event):
                entries.append(Entry(issue, event))
    # Sorting is stable: within a day the order stays that of issue and file.
    entries.sort(key=lambda entry: entry.event.day)
    return entries[-wanted.last:] if wanted.last > 0 else entries
