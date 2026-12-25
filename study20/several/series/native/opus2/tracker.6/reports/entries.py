"""Selects events of many issues for a report."""

from project.issue import Event, Issue


class Entry:
    """An event together with its issue."""

    def __init__(self, issue: Issue, event: Event) -> None:
        self.issue = issue
        self.event = event


class EntryFilter:
    """Which events are kept; empty texts and 0 mean no limit."""

    def __init__(self) -> None:
        self.person = ""
        self.first_day = ""
        self.last_day = ""
        self.last = 0
        self.only_work = False

    def keeps(self, event: Event) -> bool:
        if self.only_work and event.minutes() == 0:
            return False
        if self.person != "" and event.person != self.person:
            return False
        if self.first_day != "" and event.day < self.first_day:
            return False
        return self.last_day == "" or event.day <= self.last_day


def collect_entries(issues: list[Issue], wanted: EntryFilter) -> list[Entry]:
    """The kept events of issues that are in the order of their numbers."""
    entries: list[Entry] = []
    for issue in issues:
        for event in issue.events:
            if wanted.keeps(event):
                entries.append(Entry(issue, event))
    # Sorting is stable, so that the events of a day stay in their order.
    entries.sort(key=lambda entry: entry.event.day)
    if wanted.last > 0 and len(entries) > wanted.last:
        entries = entries[len(entries) - wanted.last:]
    return entries
