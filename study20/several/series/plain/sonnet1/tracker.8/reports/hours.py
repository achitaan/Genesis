"""The report of `hours`: the time worked, in groups."""

from forms import NONE
from model import Project
from reports.table import table
from selection import Entry
from times import time_text

GROUPINGS = ["person", "issue", "label", "month"]
MONTH_LENGTH = len("2026-03")


def _groups_of(entry: Entry, grouping: str) -> list[str]:
    """The groups under which an event counts."""
    if grouping == "person":
        return [entry.event.person]
    if grouping == "issue":
        return [f"#{entry.issue.number}"]
    if grouping == "label":
        return entry.issue.labels_or_none()
    return [entry.event.day[:MONTH_LENGTH]]


def _group_order(project: Project, entries: list[Entry], grouping: str) -> list[str]:
    """All groups that can occur, in their order."""
    if grouping == "person":
        return project.people
    if grouping == "issue":
        return [f"#{issue.number}" for issue in project.issues]
    if grouping == "label":
        return project.labels + [NONE]
    return sorted({entry.event.day[:MONTH_LENGTH] for entry in entries})


def _minutes(entries: list[Entry]) -> int:
    return sum(entry.event.minutes() for entry in entries)


def hours_report(project: Project, entries: list[Entry], grouping: str, form: str) -> list[str]:
    worked = [entry for entry in entries if entry.event.is_work()]
    members: dict[str, list[Entry]] = {
        group: [] for group in _group_order(project, worked, grouping)
    }
    for entry in worked:
        for group in _groups_of(entry, grouping):
            members[group].append(entry)
    groups = [(group, found) for group, found in members.items() if found]
    if form == "csv":
        lines = [f"{grouping},events,minutes"]
        return lines + [f"{group},{len(found)},{_minutes(found)}" for group, found in groups]
    if not worked:
        return ["no work"]
    rows = [[grouping.upper(), "EVENTS", "TIME"]]
    for group, found in groups + [("total", worked)]:
        rows.append([group, str(len(found)), time_text(_minutes(found))])
    return table(rows)
