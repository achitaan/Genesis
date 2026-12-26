"""Printing issues: formats for one issue, for lists, and the board."""

import json

from errors import refused
from fields import field_name
from model import ids
from values import show, show_or_none, show_time


def _data(project, issue):
    names = ("id", "title", "status", "priority", "owner", "due", "labels", "needs",
             "created", "updated", "minutes")
    return {name: getattr(issue, name) for name in names} | dict(project.own_values(issue))


def as_json(data):
    return json.dumps(data, indent=2).split("\n")


def _details(project, issue):
    needs = ", ".join(f"#{number} {project.issues[number].status}" for number in issue.needs)
    return [("status", issue.status), ("priority", str(issue.priority)),
            ("owner", show_or_none(issue.owner)), ("due", show_or_none(issue.due)),
            ("labels", show_or_none(issue.labels)), ("needs", needs or "none"),
            ("needed by", ids(project.needed_by(issue)) or "none"),
            ("worked", show_time(issue.minutes)),
            *((name, show_or_none(value)) for name, value in project.own_values(issue))]


def issue_text(project, issue):
    lines = [f"#{issue.id} {issue.title}" + (" (archived)" if issue.archived else "")]
    lines += [f"{name}: {value}" for name, value in _details(project, issue)]
    return lines + [""] + [f"{event.day} {event.person}: {event.text}" for event in issue.events]


def issue_markdown(project, issue):
    lines = [f"# {issue.title} (#{issue.id}{', archived' if issue.archived else ''})", "",
             "| Field | Value |", "| --- | --- |"]
    lines += [f"| {name} | {value} |" for name, value in _details(project, issue)]
    day = None
    for event in issue.events:
        if event.day != day:
            day = event.day
            lines += ["", f"## {day}", ""]
        lines.append(f"- **{event.person}** {event.text}")
    return lines


def issue_json(project, issue):
    events = [{"day": e.day, "person": e.person, "text": e.text} for e in issue.events]
    return as_json({**_data(project, issue), "events": events})


def columns(rows):
    """Lay out rows of texts as a table; the last column is not filled up."""
    last = len(rows[0]) - 1
    widths = [max(len(row[i]) for row in rows) for i in range(last)]
    return ["  ".join([text.ljust(width) for text, width in zip(row, widths)] + row[last:])
            for row in rows]


def list_table(project, issues):
    rows = [["ID", "PRI", "STATUS", "OWNER", "TITLE"]]
    rows += [[str(issue.id), str(issue.priority), issue.status, show_or_none(issue.owner),
              issue.title] for issue in issues]
    return (columns(rows) if issues else []) + [f"{len(issues)} issues"]


def list_csv(project, issues):
    def cell(value):
        text = show(value)
        return '"' + text.replace('"', '""') + '"' if "," in text or '"' in text else text
    names = "id,title,status,priority,owner,due,labels,needs,created,updated,minutes"
    return [",".join([names, *project.fields])] + [
        ",".join(cell(value) for value in _data(project, issue).values()) for issue in issues]


def list_json(project, issues):
    return as_json([_data(project, issue) for issue in issues])


ISSUE_FORMATS = {"text": issue_text, "markdown": issue_markdown, "json": issue_json}
LIST_FORMATS = {"table": list_table, "csv": list_csv, "json": list_json}

# grouping: (all groups of a project in order, groups of one issue)
GROUPINGS = {
    "status": (lambda project: project.statuses, lambda issue: [issue.status]),
    "priority": (lambda project: [1, 2, 3, 4, 5], lambda issue: [issue.priority]),
    "owner": (lambda project: project.people + ["none"], lambda issue: [issue.owner or "none"]),
    "label": (lambda project: project.labels + ["none"], lambda issue: issue.labels or ["none"]),
}


def grouping_name(raw):
    return raw if raw in GROUPINGS else field_name(raw)


def grouping(project, name):
    """(all groups in order, groups of one issue) for a grouping or an own field."""
    if name in GROUPINGS:
        groups, groups_of = GROUPINGS[name]
        return groups(project), groups_of
    words = project.field(name).words
    if not words:
        raise refused(f"cannot group by {name}")
    return [*words, "none"], lambda issue: [issue.own.get(name, "none")]


def board(project, issues, groups, groups_of):
    lines = [project.name]
    for group in groups:
        members = [issue.id for issue in issues if group in groups_of(issue)]
        lines.append(f"{group}: {len(members)}" + (f" ({ids(members)})" if members else ""))
    return lines
