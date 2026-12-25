"""The command board: the issues in groups."""
from trackerlib import values
from trackerlib.errors import refused
from trackerlib.query import find
from trackerlib.store import load

GROUPINGS = ["status", "priority", "owner", "label"]


def group_line(name, numbers):
    line = name + ": " + str(len(numbers))
    if len(numbers) > 0:
        line += " (" + values.id_list(numbers) + ")"
    return line


def groups_of(project, by):
    """The names of the groups, and a function for the groups of an issue."""
    if by == "status":
        return project.workflow.statuses, lambda issue: [issue.status]
    if by == "priority":
        return [str(priority) for priority in range(1, 6)], lambda issue: [str(issue.priority)]
    if by == "owner":
        return project.people + ["none"], lambda issue: [issue.owner or "none"]
    if by == "label":
        return project.labels + ["none"], lambda issue: issue.labels or ["none"]
    field = project.known_field(by)
    if field.kind != "words":
        raise refused("cannot group by " + by)
    return field.words + ["none"], lambda issue: [issue.field_text(by) or "none"]


def board(folder, query, with_archived, by):
    project = load(folder)
    issues = find(project, query, with_archived)
    names, groups_with = groups_of(project, by)
    lines = [project.name]
    for name in names:
        lines.append(group_line(name, [issue.number for issue in issues if name in groups_with(issue)]))
    return lines
