"""The formats of `history`."""

from selection import Entry
from times import time_text
from model import Project
from reports.jsontext import json_list, json_object, json_text
from reports.table import table

SUMMARY_HEADING = ["PERSON", "OPENED", "CHANGED", "SAID", "WORKED"]


def _by_day(entries: list[Entry]) -> dict[str, list[Entry]]:
    days: dict[str, list[Entry]] = {}
    for entry in entries:
        days.setdefault(entry.event.day, []).append(entry)
    return days


def _text(entries: list[Entry]) -> list[str]:
    lines: list[str] = []
    for day, members in _by_day(entries).items():
        lines.append(day)
        for entry in members:
            lines.append(f"  #{entry.issue.number} {entry.event.person}: {entry.event.text}")
        lines.append("")
    lines.append(f"{len(entries)} events")
    return lines


def _markdown(project: Project, entries: list[Entry]) -> list[str]:
    lines = [f"# {project.name}"]
    for day, members in _by_day(entries).items():
        lines.extend(["", f"## {day}", ""])
        for entry in members:
            issue, event = entry.issue, entry.event
            lines.append(f"- **{event.person}** #{issue.number} {issue.title}: {event.text}")
    return lines


def _json(entries: list[Entry]) -> list[str]:
    objects = [
        json_object(
            [
                ("day", json_text(entry.event.day)),
                ("issue", str(entry.issue.number)),
                ("title", json_text(entry.issue.title)),
                ("person", json_text(entry.event.person)),
                ("text", json_text(entry.event.text)),
            ]
        )
        for entry in entries
    ]
    return [json_list(objects)]


def _column(text: str) -> int:
    """The column of the summary in which an event without work is counted."""
    if text == "opened":
        return 0
    return 2 if text.startswith("says ") else 1


def _summary(project: Project, entries: list[Entry]) -> list[str]:
    counts = {person: [0, 0, 0] for person in project.people}
    minutes = {person: 0 for person in project.people}
    for entry in entries:
        event = entry.event
        if event.is_work():
            minutes[event.person] += event.minutes()
        else:
            counts[event.person][_column(event.text)] += 1
    totals = [sum(column) for column in zip(*counts.values())]
    rows = [SUMMARY_HEADING]
    lines = [(person, counts[person], minutes[person]) for person in project.people]
    for name, numbers, worked in lines + [("total", totals, sum(minutes.values()))]:
        rows.append([name] + [str(number) for number in numbers] + [time_text(worked)])
    return table(rows)


def history_report(project: Project, entries: list[Entry], form: str) -> list[str]:
    if form == "json":
        return _json(entries)
    if form == "markdown":
        return _markdown(project, entries)
    if form == "summary":
        return _summary(project, entries)
    return _text(entries)
