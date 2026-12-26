"""The report of `hours`: how long people have worked."""

from project.files import Project
from project.values import NOBODY
from project.worktime import format_time
from reports.entries import Entry
from reports.table import table_lines

HOURS_GROUPINGS = ["person", "issue", "label", "month"]


class HoursGroup:
    """The events with work that belong together."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.events = 0
        self.minutes = 0

    def add(self, entry: Entry) -> None:
        self.events += 1
        self.minutes += entry.event.minutes()


def hours_report(project: Project, entries: list[Entry], grouping: str, style: str) -> str:
    """The report about entries with work."""
    groups: list[HoursGroup] = []
    for name in group_names(project, entries, grouping):
        group = HoursGroup(name)
        for entry in entries:
            if name in groups_of(entry, grouping):
                group.add(entry)
        if group.events > 0:
            groups.append(group)
    if style == "csv":
        return as_csv(groups, grouping)
    if not entries:
        return "no work\n"
    total = HoursGroup("total")
    for entry in entries:
        total.add(entry)
    return as_table(groups + [total], grouping)


def group_names(project: Project, entries: list[Entry], grouping: str) -> list[str]:
    """The possible groups in their order."""
    if grouping == "person":
        return project.people
    if grouping == "label":
        return project.labels + [NOBODY]
    if grouping == "month":
        return sorted({month_of(entry) for entry in entries})
    numbers = sorted({entry.issue.number for entry in entries})
    return [f"#{number}" for number in numbers]


def groups_of(entry: Entry, grouping: str) -> list[str]:
    """The groups to which an entry belongs."""
    if grouping == "person":
        return [entry.event.person]
    if grouping == "label":
        return entry.issue.labels if entry.issue.labels else [NOBODY]
    if grouping == "month":
        return [month_of(entry)]
    return [f"#{entry.issue.number}"]


def month_of(entry: Entry) -> str:
    return entry.event.day[:7]


def as_table(groups: list[HoursGroup], grouping: str) -> str:
    rows = [[grouping.upper(), "EVENTS", "TIME"]]
    for group in groups:
        rows.append([group.name, str(group.events), format_time(group.minutes)])
    return "\n".join(table_lines(rows)) + "\n"


def as_csv(groups: list[HoursGroup], grouping: str) -> str:
    lines = [grouping + ",events,minutes"]
    for group in groups:
        lines.append(f"{group.name},{group.events},{group.minutes}")
    return "\n".join(lines) + "\n"
