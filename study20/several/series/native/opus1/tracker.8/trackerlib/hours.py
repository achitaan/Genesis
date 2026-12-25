"""The command hours: the recorded work in groups."""
from trackerlib.history import collect
from trackerlib.matching import find
from trackerlib.store import load
from trackerlib.tables import table
from trackerlib.worktime import time_text

GROUPINGS = ["person", "issue", "label", "month"]


def groups_of(entry, by):
    """The names of the groups under which an entry counts."""
    if by == "person":
        return [entry.event.person]
    if by == "issue":
        return ["#" + str(entry.issue.number)]
    if by == "month":
        return [entry.event.day[0:7]]
    if len(entry.issue.labels) == 0:
        return ["none"]
    return entry.issue.labels


def group_names(project, entries, by):
    """All groups that there could be, in their order."""
    if by == "person":
        return project.people
    if by == "issue":
        return ["#" + str(issue.number) for issue in project.issues]
    if by == "month":
        return sorted(set([entry.event.day[0:7] for entry in entries]))
    return project.labels + ["none"]


def total_minutes(entries):
    return sum([entry.event.minutes for entry in entries])


def table_lines(names, groups, entries, by):
    if len(entries) == 0:
        return ["no work"]
    rows = [[by.upper(), "EVENTS", "TIME"]]
    for name in names:
        rows.append([name, str(len(groups[name])), time_text(total_minutes(groups[name]))])
    rows.append(["total", str(len(entries)), time_text(total_minutes(entries))])
    return table(rows)


def csv_lines(names, groups, by):
    lines = [by + ",events,minutes"]
    for name in names:
        lines.append(name + "," + str(len(groups[name])) + "," + str(total_minutes(groups[name])))
    return lines


def hours(folder, query, with_archived, selection, by, style):
    project = load(folder)
    entries = [entry for entry in collect(find(project, query, with_archived), selection) if entry.event.minutes > 0]
    groups = {}
    for entry in entries:
        for name in groups_of(entry, by):
            if name not in groups:
                groups[name] = []
            groups[name].append(entry)
    names = [name for name in group_names(project, entries, by) if name in groups]
    if style == "csv":
        return csv_lines(names, groups, by)
    return table_lines(names, groups, entries, by)
