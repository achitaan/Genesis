"""The command history: the events of the whole project."""
from trackerlib.changes import check_person
from trackerlib.layout import as_json
from trackerlib.layout import table
from trackerlib.query import find
from trackerlib.store import load
from trackerlib.worktime import is_work
from trackerlib.worktime import time_text


class Selection:
    """Which events to keep. Empty texts and 0 mean no restriction."""

    def __init__(self, first_day, last_day, person="", last_count=0):
        self.person = person
        self.first_day = first_day
        self.last_day = last_day
        self.last_count = last_count

    def keeps(self, event):
        if self.person != "" and event.person != self.person:
            return False
        if self.first_day != "" and event.day < self.first_day:
            return False
        return self.last_day == "" or event.day <= self.last_day


def select(issues, selection):
    """The kept (issue, event) pairs in the order of the history."""
    entries = [(issue, event) for issue in issues for event in issue.events if selection.keeps(event)]
    entries.sort(key=lambda entry: (entry[1].day, entry[0].number))
    if selection.last_count > 0:
        entries = entries[-selection.last_count:]
    return entries


def by_day(entries):
    """Pairs of a day and its entries."""
    days = []
    for entry in entries:
        day = entry[1].day
        if len(days) == 0 or days[-1][0] != day:
            days.append((day, []))
        days[-1][1].append(entry)
    return days


def text_lines(project, entries):
    lines = []
    for day, members in by_day(entries):
        lines.append(day)
        for issue, event in members:
            lines.append("  #" + str(issue.number) + " " + event.person + ": " + event.text)
        lines.append("")
    lines.append(str(len(entries)) + " events")
    return lines


def markdown_lines(project, entries):
    lines = ["# " + project.name]
    for day, members in by_day(entries):
        lines.extend(["", "## " + day, ""])
        for issue, event in members:
            lines.append("- **" + event.person + "** #" + str(issue.number) + " " + issue.title + ": " + event.text)
    return lines


def json_lines(project, entries):
    return [as_json([{
        "day": event.day,
        "issue": issue.number,
        "title": issue.title,
        "person": event.person,
        "text": event.text,
    } for issue, event in entries])]


def kind_of(event):
    """The column of the summary that the event belongs to."""
    if event.text == "opened":
        return 0
    if event.text.startswith("says "):
        return 2
    if is_work(event.text):
        return 3
    return 1


def summary_lines(project, entries):
    counts = {person: [0, 0, 0, 0] for person in project.people}
    total = [0, 0, 0, 0]
    for _, event in entries:
        kind = kind_of(event)
        amount = event.minutes() if kind == 3 else 1
        counts[event.person][kind] += amount
        total[kind] += amount
    rows = [["PERSON", "OPENED", "CHANGED", "SAID", "WORKED"]]
    for name, numbers in list(counts.items()) + [("total", total)]:
        rows.append([name] + [str(number) for number in numbers[:3]] + [time_text(numbers[3])])
    return table(rows)


STYLES = {
    "text": text_lines,
    "markdown": markdown_lines,
    "json": json_lines,
    "summary": summary_lines,
}


def history(folder, query, with_archived, selection, style):
    project = load(folder)
    issues = find(project, query, with_archived)
    if selection.person != "":
        check_person(project, selection.person)
    return STYLES[style](project, select(issues, selection))
