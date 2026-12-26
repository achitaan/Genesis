"""The command history: the events of the whole project."""
from trackerlib.errors import refused
from trackerlib.matching import find
from trackerlib.reports import as_json
from trackerlib.store import load
from trackerlib.tables import table
from trackerlib.worktime import time_text


class Selection:
    """Which events to keep. An empty text or 0 stands for no limit."""

    def __init__(self, person, first_day, last_day, last):
        self.person = person
        self.first_day = first_day
        self.last_day = last_day
        self.last = last

    def keeps(self, event):
        if self.person != "" and event.person != self.person:
            return False
        if self.first_day != "" and event.day < self.first_day:
            return False
        return self.last_day == "" or event.day <= self.last_day


class Entry:
    """An event together with its issue."""

    def __init__(self, issue, event):
        self.issue = issue
        self.event = event


def collect(issues, selection):
    """The entries that are kept, by day, then issue, then place in the file."""
    found = []
    for issue in issues:
        for event in issue.events:
            if selection.keeps(event):
                found.append(Entry(issue, event))
    order = sorted([(found[position].event.day, position) for position in range(len(found))])
    if selection.last > 0:
        order = order[-selection.last:]
    return [found[position] for day, position in order]


def text_lines(entries):
    lines = []
    day = ""
    for entry in entries:
        event = entry.event
        if event.day != day:
            if day != "":
                lines.append("")
            day = event.day
            lines.append(day)
        lines.append("  #" + str(entry.issue.number) + " " + event.person + ": " + event.text)
    if len(entries) > 0:
        lines.append("")
    lines.append(str(len(entries)) + " events")
    return lines


def markdown_lines(project, entries):
    lines = ["# " + project.name]
    day = ""
    for entry in entries:
        event = entry.event
        if event.day != day:
            day = event.day
            lines.extend(["", "## " + day, ""])
        lines.append("- **" + event.person + "** #" + str(entry.issue.number) + " "
                     + entry.issue.title + ": " + event.text)
    return lines


def json_lines(entries):
    return [as_json([{
        "day": entry.event.day,
        "issue": entry.issue.number,
        "title": entry.issue.title,
        "person": entry.event.person,
        "text": entry.event.text,
    } for entry in entries])]


def summary_row(name, events):
    """The counts of the kinds of events, and the sum of the work."""
    opened = len([event for event in events if event.text == "opened"])
    said = len([event for event in events if event.text.startswith("says ")])
    worked = len([event for event in events if event.minutes > 0])
    changed = len(events) - opened - said - worked
    minutes = sum([event.minutes for event in events])
    return [name, str(opened), str(changed), str(said), time_text(minutes)]


def summary_lines(project, entries):
    rows = [["PERSON", "OPENED", "CHANGED", "SAID", "WORKED"]]
    for person in project.people:
        rows.append(summary_row(person, [entry.event for entry in entries if entry.event.person == person]))
    rows.append(summary_row("total", [entry.event for entry in entries]))
    return table(rows)


def history(folder, query, with_archived, selection, style):
    project = load(folder)
    issues = find(project, query, with_archived)
    if selection.person != "" and selection.person not in project.people:
        raise refused("unknown person " + selection.person)
    entries = collect(issues, selection)
    if style == "markdown":
        return markdown_lines(project, entries)
    if style == "json":
        return json_lines(entries)
    if style == "summary":
        return summary_lines(project, entries)
    return text_lines(entries)
