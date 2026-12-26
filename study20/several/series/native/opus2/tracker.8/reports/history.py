"""The report of `history`: the events of many issues."""

from project.files import Project
from project.issue import Event
from project.worktime import format_time
from reports.entries import Entry
from reports.jsontext import json_list, json_object, json_string
from reports.table import table_lines

SUMMARY_HEADINGS = ["PERSON", "OPENED", "CHANGED", "SAID", "WORKED"]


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


class SummaryRow:
    """Counts the events of a person or of all people."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.opened = 0
        self.changed = 0
        self.said = 0
        self.minutes = 0

    def add(self, event: Event) -> None:
        minutes = event.minutes()
        if minutes > 0:
            self.minutes += minutes
        elif event.text == "opened":
            self.opened += 1
        elif event.text.startswith("says "):
            self.said += 1
        else:
            self.changed += 1

    def cells(self) -> list[str]:
        return [
            self.name, str(self.opened), str(self.changed), str(self.said),
            format_time(self.minutes),
        ]


def as_summary(project: Project, entries: list[Entry]) -> str:
    rows = [SUMMARY_HEADINGS]
    for person in project.people:
        row = SummaryRow(person)
        for entry in entries:
            if entry.event.person == person:
                row.add(entry.event)
        rows.append(row.cells())
    total = SummaryRow("total")
    for entry in entries:
        total.add(entry.event)
    rows.append(total.cells())
    return "\n".join(table_lines(rows)) + "\n"
