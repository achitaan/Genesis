"""The report of `history`."""

from project.files import Project
from project.history import Entry
from project.issue import Event
from project.worktime import format_time, is_work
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


def group_by_day(entries: list[Entry]) -> list[tuple[str, list[Entry]]]:
    """The entries, which are in order, divided into days."""
    days: list[tuple[str, list[Entry]]] = []
    for entry in entries:
        if not days or days[-1][0] != entry.event.day:
            days.append((entry.event.day, []))
        days[-1][1].append(entry)
    return days


def as_text(entries: list[Entry]) -> str:
    lines: list[str] = []
    for day, members in group_by_day(entries):
        lines.append(day)
        for entry in members:
            lines.append(f"  #{entry.issue.number} {entry.event.person}: {entry.event.text}")
        lines.append("")
    lines.append(f"{len(entries)} events")
    return "\n".join(lines) + "\n"


def as_markdown(project: Project, entries: list[Entry]) -> str:
    lines = ["# " + project.name]
    for day, members in group_by_day(entries):
        lines.extend(["", "## " + day, ""])
        for entry in members:
            issue = entry.issue
            event = entry.event
            lines.append(f"- **{event.person}** #{issue.number} {issue.title}: {event.text}")
    return "\n".join(lines) + "\n"


def as_json(entries: list[Entry]) -> str:
    objects: list[str] = []
    for entry in entries:
        objects.append(json_object([
            ("day", json_string(entry.event.day)),
            ("issue", str(entry.issue.number)),
            ("title", json_string(entry.issue.title)),
            ("person", json_string(entry.event.person)),
            ("text", json_string(entry.event.text)),
        ]))
    return json_list(objects) + "\n"


def as_summary(project: Project, entries: list[Entry]) -> str:
    events = [entry.event for entry in entries]
    rows = [SUMMARY_HEADINGS]
    for person in project.people:
        own = [event for event in events if event.person == person]
        rows.append([person] + count_kinds(own))
    rows.append(["total"] + count_kinds(events))
    return "\n".join(table_lines(rows)) + "\n"


def count_kinds(events: list[Event]) -> list[str]:
    """How many events opened an issue, changed one, and said something; the work."""
    opened = len([event for event in events if event.text == "opened"])
    said = len([event for event in events if event.text.startswith("says ")])
    work = [event.worked() for event in events if is_work(event.text)]
    changed = len(events) - opened - said - len(work)
    return [str(opened), str(changed), str(said), format_time(sum(work))]
