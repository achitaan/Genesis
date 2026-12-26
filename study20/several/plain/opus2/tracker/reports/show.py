"""Reports about one issue."""

from itertools import groupby

from reports.jsontext import issue_object, json_text
from values import NONE, show_ids, show_list


def _text(project, issue):
    lines = [f"#{issue.id} {issue.title}"]
    lines += [f"{name}: {value}" for name, value in _fields(project, issue)]
    lines.append("")
    lines += [f"{event.day} {event.person}: {event.text}" for event in issue.events]
    return "\n".join(lines)


def _markdown(project, issue):
    lines = [f"# {issue.title} (#{issue.id})", "", "| Field | Value |", "| --- | --- |"]
    lines += [f"| {name} | {value} |" for name, value in _fields(project, issue)]
    for day, events in groupby(issue.events, key=lambda event: event.day):
        lines += ["", f"## {day}", ""]
        lines += [f"- **{event.person}** {event.text}" for event in events]
    return "\n".join(lines)


def _json(project, issue):
    return json_text(issue_object(issue) | {"events": [event._asdict() for event in issue.events]})


SHOW_FORMATS = {"text": _text, "markdown": _markdown, "json": _json}


def _fields(project, issue):
    """The names and values that the readable formats show."""
    needs = [f"#{number} {project.issue(number).status}" for number in issue.needs]
    fields = {
        "status": issue.status,
        "priority": issue.priority,
        "owner": issue.owner,
        "labels": show_list(issue.labels),
        "needs": show_list(needs),
        "needed by": show_ids(project.needed_by(issue)),
    }
    return [(name, value or NONE) for name, value in fields.items()]
