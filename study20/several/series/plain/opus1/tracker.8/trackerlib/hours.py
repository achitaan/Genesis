"""The command hours: the recorded work in groups."""
from trackerlib import worktime
from trackerlib.history import select
from trackerlib.layout import table
from trackerlib.query import find
from trackerlib.store import load

GROUPINGS = ["person", "issue", "label", "month"]
STYLES = ["table", "csv"]


def groups_with(issue, event, by):
    """The names of the groups in which an event counts."""
    if by == "person":
        return [event.person]
    if by == "issue":
        return ["#" + str(issue.number)]
    if by == "label":
        return issue.labels or ["none"]
    return [event.day[:7]]


def group_names(project, entries, by):
    """All groups that there may be, in the order of the report."""
    if by == "person":
        return project.people
    if by == "issue":
        return ["#" + str(issue.number) for issue in project.issues]
    if by == "label":
        return project.labels + ["none"]
    return sorted({event.day[:7] for _, event in entries})


def count_groups(project, entries, by):
    """Triples of a group, its number of events and its minutes."""
    counts = {name: [0, 0] for name in group_names(project, entries, by)}
    for issue, event in entries:
        for name in groups_with(issue, event, by):
            counts[name][0] += 1
            counts[name][1] += event.minutes()
    return [(name, events, minutes) for name, (events, minutes) in counts.items() if events > 0]


def csv_lines(by, groups):
    lines = [by + ",events,minutes"]
    lines.extend([name + "," + str(events) + "," + str(minutes) for name, events, minutes in groups])
    return lines


def table_lines(by, groups, entries):
    if len(entries) == 0:
        return ["no work"]
    total = ("total", len(entries), sum([event.minutes() for _, event in entries]))
    rows = [[by.upper(), "EVENTS", "TIME"]]
    for name, events, minutes in groups + [total]:
        rows.append([name, str(events), worktime.time_text(minutes)])
    return table(rows)


def hours(folder, query, with_archived, by, selection, style):
    project = load(folder)
    entries = [(issue, event) for issue, event in select(find(project, query, with_archived), selection)
               if worktime.is_work(event.text)]
    groups = count_groups(project, entries, by)
    if style == "csv":
        return csv_lines(by, groups)
    return table_lines(by, groups, entries)
