"""One issue in full, for `show`."""

from itertools import groupby

from reports.data import issue_data_with_events, json_lines
from values import NONE, join_list


def _fields(tracker, issue):
    needs = [f"#{number} {tracker.issue(number).status}" for number in issue.needs]
    needed_by = [f"#{number}" for number in tracker.needed_by(issue)]
    return [
        ("status", issue.status),
        ("priority", issue.priority),
        ("owner", issue.owner or NONE),
        ("labels", join_list(issue.labels) or NONE),
        ("needs", join_list(needs) or NONE),
        ("needed by", join_list(needed_by) or NONE),
    ]


def _text(tracker, issue):
    return [
        f"#{issue.id} {issue.title}",
        *(f"{name}: {value}" for name, value in _fields(tracker, issue)),
        "",
        *(f"{event.day} {event.person}: {event.text}" for event in issue.events),
    ]


def _markdown(tracker, issue):
    lines = [f"# {issue.title} (#{issue.id})", "", "| Field | Value |", "| --- | --- |"]
    lines += [f"| {name} | {value} |" for name, value in _fields(tracker, issue)]
    for day, events in groupby(issue.events, key=lambda event: event.day):
        lines += ["", f"## {day}", ""]
        lines += [f"- **{event.person}** {event.text}" for event in events]
    return lines


def _json(tracker, issue):
    return json_lines(issue_data_with_events(issue))


FORMATS = {"text": _text, "markdown": _markdown, "json": _json}


def issue_lines(tracker, issue, form):
    return FORMATS[form](tracker, issue)
