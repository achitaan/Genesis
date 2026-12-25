"""The formats of `history`."""

from journal import Entry
from model import Project
from reports.jsontext import json_list, json_object, json_text
from reports.table import table
from worktime import format_time, minutes_of_event

SUMMARY_HEADING = ["PERSON", "OPENED", "CHANGED", "SAID", "WORKED"]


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


def _summary_row(name: str, counts: list[int], minutes: int) -> list[str]:
    return [name] + [str(count) for count in counts] + [format_time(minutes)]


def _summary(project: Project, entries: list[Entry]) -> list[str]:
    counts: dict[str, list[int]] = {}
    minutes: dict[str, int] = {}
    for person in project.people:
        counts[person] = [0, 0, 0]
        minutes[person] = 0
    totals = [0, 0, 0]
    total_minutes = 0
    for entry in entries:
        person = entry.event.person
        worked = minutes_of_event(entry.event.text)
        if worked:
            minutes[person] += worked
            total_minutes += worked
        else:
            column = _column(entry.event.text)
            counts[person][column] += 1
            totals[column] += 1
    rows = [SUMMARY_HEADING]
    for person in project.people:
        rows.append(_summary_row(person, counts[person], minutes[person]))
    rows.append(_summary_row("total", totals, total_minutes))
    return table(rows)


def show_history(project: Project, entries: list[Entry], form: str) -> list[str]:
    if form == "json":
        return [json_list([_json_entry(entry) for entry in entries])]
    if form == "markdown":
        return _markdown(project, entries)
    if form == "summary":
        return _summary(project, entries)
    return _text(entries)
