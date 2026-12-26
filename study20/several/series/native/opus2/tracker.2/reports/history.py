"""The report of `history`: the events of many issues."""

from project.issue import Event, Issue
from project.files import Project
from reports.jsontext import json_list, json_object, json_string
from reports.table import table_lines

SUMMARY_HEADINGS = ["PERSON", "OPENED", "CHANGED", "SAID"]


class Entry:
    """An event together with its issue."""

    def __init__(self, issue: Issue, event: Event) -> None:
        self.issue = issue
        self.event = event


class HistoryFilter:
    """Which events are kept; empty texts and 0 mean no limit."""

    def __init__(self) -> None:
        self.person = ""
        self.first_day = ""
        self.last_day = ""
        self.last = 0

    def keeps(self, event: Event) -> bool:
        if self.person != "" and event.person != self.person:
            return False
        if self.first_day != "" and event.day < self.first_day:
            return False
        return self.last_day == "" or event.day <= self.last_day


def collect_entries(issues: list[Issue], wanted: HistoryFilter) -> list[Entry]:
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


def history_report(project: Project, entries: list[Entry], style: str) -> str:
    if style == "json":
        return as_json(entries)
    if style == "markdown":
        return as_markdown(project, entries)
    if style == "summary":
        return as_summary(project, entries)
    return as_text(entries)


def as_text(entries: list[Entry]) -> str:
    lines: list[str] = []
    day = ""
    for entry in entries:
        event = entry.event
        if event.day != day:
            if day != "":
                lines.append("")
            day = event.day
            lines.append(day)
        lines.append(f"  #{entry.issue.number} {event.person}: {event.text}")
    if entries:
        lines.append("")
    lines.append(f"{len(entries)} events")
    return "\n".join(lines) + "\n"


def as_markdown(project: Project, entries: list[Entry]) -> str:
    lines = ["# " + project.name]
    day = ""
    for entry in entries:
        event = entry.event
        if event.day != day:
            day = event.day
            lines.extend(["", "## " + day, ""])
        issue = entry.issue
        lines.append(f"- **{event.person}** #{issue.number} {issue.title}: {event.text}")
    return "\n".join(lines) + "\n"


def as_json(entries: list[Entry]) -> str:
    elements: list[str] = []
    for entry in entries:
        elements.append(json_object([
            ("day", json_string(entry.event.day)),
            ("issue", str(entry.issue.number)),
            ("title", json_string(entry.issue.title)),
            ("person", json_string(entry.event.person)),
            ("text", json_string(entry.event.text)),
        ]))
    return json_list(elements) + "\n"


def as_summary(project: Project, entries: list[Entry]) -> str:
    rows = [SUMMARY_HEADINGS]
    totals = [0, 0, 0]
    for person in project.people:
        counts = [0, 0, 0]
        for entry in entries:
            if entry.event.person == person:
                counts[summary_column(entry.event.text)] += 1
        rows.append([person] + [str(count) for count in counts])
        for column in range(len(totals)):
            totals[column] += counts[column]
    rows.append(["total"] + [str(total) for total in totals])
    return "\n".join(table_lines(rows)) + "\n"


def summary_column(text: str) -> int:
    """The column, after that of the person, in which an event counts."""
    if text == "opened":
        return 0
    return 2 if text.startswith("says ") else 1
