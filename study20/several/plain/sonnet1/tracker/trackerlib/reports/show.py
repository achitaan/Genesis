"""One issue."""
from itertools import groupby

from ..formats import event_line
from ..model import join_list, needed_by
from . import as_object, to_json, to_lines


def _fields(issue, issues):
    needs = ("#%d %s" % (n, issues[n].status) if n in issues else "#%d" % n
             for n in issue.needs)
    return [("status", issue.status), ("priority", issue.priority),
            ("owner", issue.owner or "none"),
            ("labels", join_list(issue.labels, "none")),
            ("needs", join_list(needs, "none")),
            ("needed by", join_list(
                ("#%d" % n for n in needed_by(issue, issues)), "none"))]


def _text(issue, issues):
    lines = ["#%d %s" % (issue.id, issue.title)]
    lines += ["%s: %s" % pair for pair in _fields(issue, issues)]
    lines.append("")
    lines += [event_line(e) for e in issue.events]
    return to_lines(lines)


def _markdown(issue, issues):
    lines = ["# %s (#%d)" % (issue.title, issue.id), "",
             "| Field | Value |", "| --- | --- |"]
    lines += ["| %s | %s |" % pair for pair in _fields(issue, issues)]
    for day, events in groupby(issue.events, key=lambda e: e.day):
        lines += ["", "## " + day, ""]
        lines += ["- **%s** %s" % (e.person, e.text) for e in events]
    return to_lines(lines)


def render(issue, issues, style):
    if style == "json":
        data = as_object(issue)
        data["events"] = [{"day": e.day, "person": e.person, "text": e.text}
                          for e in issue.events]
        return to_json(data)
    if style == "markdown":
        return _markdown(issue, issues)
    return _text(issue, issues)
