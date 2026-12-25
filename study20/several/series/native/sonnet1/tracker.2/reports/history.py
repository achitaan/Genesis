"""The formats of `history`."""

from journal import Entry
from model import Project
from reports.jsontext import json_list, json_object, json_text
from reports.table import table

SUMMARY_HEADING = ["PERSON", "OPENED", "CHANGED", "SAID"]


def _text(entries: list[Entry]) -> list[str]:
    lines: list[str] = []
    day = ""
    for entry in entries:
        event = entry.event
        if event.day != day:
            if day:
                lines.append("")
            day = event.day
            lines.append(day)
        lines.append(f"  #{entry.issue.number} {event.person}: {event.text}")
    if entries:
        lines.append("")
    lines.append(f"{len(entries)} events")
    return lines


def _markdown(project: Project, entries: list[Entry]) -> list[str]:
    lines = [f"# {project.name}"]
    day = ""
    for entry in entries:
        event = entry.event
        issue = entry.issue
        if event.day != day:
            day = event.day
            lines.extend(["", f"## {day}", ""])
        lines.append(f"- **{event.person}** #{issue.number} {issue.title}: {event.text}")
    return lines


def _json_entry(entry: Entry) -> str:
    return json_object(
        [
            ("day", json_text(entry.event.day)),
            ("issue", str(entry.issue.number)),
            ("title", json_text(entry.issue.title)),
            ("person", json_text(entry.event.person)),
            ("text", json_text(entry.event.text)),
        ]
    )


def _column(text: str) -> int:
    """The column of the summary in which an event counts."""
    if text == "opened":
        return 0
    if text.startswith("says "):
        return 2
    return 1


def _summary(project: Project, entries: list[Entry]) -> list[str]:
    counts: dict[str, list[int]] = {}
    for person in project.people:
        counts[person] = [0, 0, 0]
    totals = [0, 0, 0]
    for entry in entries:
        column = _column(entry.event.text)
        counts[entry.event.person][column] += 1
        totals[column] += 1
    rows = [SUMMARY_HEADING]
    for person in project.people:
        rows.append([person] + [str(count) for count in counts[person]])
    rows.append(["total"] + [str(count) for count in totals])
    return table(rows)


def show_history(project: Project, entries: list[Entry], form: str) -> list[str]:
    if form == "json":
        return [json_list([_json_entry(entry) for entry in entries])]
    if form == "markdown":
        return _markdown(project, entries)
    if form == "summary":
        return _summary(project, entries)
    return _text(entries)
