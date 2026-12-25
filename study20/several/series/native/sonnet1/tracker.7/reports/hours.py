"""The report of `hours`: the times of work in groups."""

from forms import NONE
from journal import Entry
from model import Project
from reports.table import table
from worktime import format_time, minutes_of_event


def _groups_of(entry: Entry, by: str) -> list[str]:
    if by == "person":
        return [entry.event.person]
    if by == "issue":
        return [f"#{entry.issue.number}"]
    if by == "label":
        return entry.issue.labels_or_none()
    return [entry.event.day[:7]]


def _ordered_groups(project: Project, entries: list[Entry], by: str) -> list[str]:
    """All groups that may have work, in the order of the report."""
    if by == "person":
        return project.people
    if by == "label":
        return project.labels + [NONE]
    if by == "issue":
        numbers = sorted(set([entry.issue.number for entry in entries]))
        return [f"#{number}" for number in numbers]
    return sorted(set([entry.event.day[:7] for entry in entries]))


def show_hours(project: Project, entries: list[Entry], by: str, form: str) -> list[str]:
    """The report of the entries, all of which are events with work."""
    counts: dict[str, int] = {}
    sums: dict[str, int] = {}
    total = 0
    for entry in entries:
        minutes = minutes_of_event(entry.event.text)
        total += minutes
        for group in _groups_of(entry, by):
            counts[group] = counts.get(group, 0) + 1
            sums[group] = sums.get(group, 0) + minutes
    groups = [group for group in _ordered_groups(project, entries, by) if group in counts]
    if form == "csv":
        lines = [f"{by},events,minutes"]
        lines.extend([f"{group},{counts[group]},{sums[group]}" for group in groups])
        return lines
    if not entries:
        return ["no work"]
    rows = [[by.upper(), "EVENTS", "TIME"]]
    for group in groups:
        rows.append([group, str(counts[group]), format_time(sums[group])])
    rows.append(["total", str(len(entries)), format_time(total)])
    return table(rows)
