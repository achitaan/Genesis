"""The report of `hours`: the recorded work in groups."""

from project.files import Project
from project.history import Entry
from project.values import NOBODY
from project.worktime import format_time
from reports.table import table_lines


def hours_report(project: Project, entries: list[Entry], grouping: str, style: str) -> str:
    """Reports the entries with work; all of them are in the order of their days."""
    work = [entry for entry in entries if entry.event.worked() > 0]
    groups: list[tuple[str, list[Entry]]] = []
    for name in group_names(project, work, grouping):
        members = [entry for entry in work if name in groups_of(entry, grouping)]
        if members:
            groups.append((name, members))
    if style == "csv":
        return as_csv(groups, grouping)
    return as_table(groups, work, grouping)


def group_names(project: Project, work: list[Entry], grouping: str) -> list[str]:
    """The groups in their order; some may turn out to be empty."""
    if grouping == "person":
        return project.people
    if grouping == "label":
        return project.labels + [NOBODY]
    if grouping == "issue":
        return [f"#{number}" for number in sorted({entry.issue.number for entry in work})]
    return sorted({month_of(entry) for entry in work})


def groups_of(entry: Entry, grouping: str) -> list[str]:
    if grouping == "person":
        return [entry.event.person]
    if grouping == "label":
        return entry.issue.labels if entry.issue.labels else [NOBODY]
    if grouping == "issue":
        return [f"#{entry.issue.number}"]
    return [month_of(entry)]


def month_of(entry: Entry) -> str:
    return entry.event.day[:len("2026-03")]


def minutes_of(entries: list[Entry]) -> int:
    return sum([entry.event.worked() for entry in entries])


def as_table(groups: list[tuple[str, list[Entry]]], work: list[Entry], grouping: str) -> str:
    if not work:
        return "no work\n"
    rows = [[grouping.upper(), "EVENTS", "TIME"]]
    for name, members in groups + [("total", work)]:
        rows.append([name, str(len(members)), format_time(minutes_of(members))])
    return "\n".join(table_lines(rows)) + "\n"


def as_csv(groups: list[tuple[str, list[Entry]]], grouping: str) -> str:
    lines = [grouping + ",events,minutes"]
    for name, members in groups:
        lines.append(f"{name},{len(members)},{minutes_of(members)}")
    return "\n".join(lines) + "\n"
