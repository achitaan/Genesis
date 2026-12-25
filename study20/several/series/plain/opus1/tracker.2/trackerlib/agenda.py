"""The command agenda: what has to be done next."""
from trackerlib import values
from trackerlib.layout import or_none
from trackerlib.query import find
from trackerlib.store import load

GROUPS = ["overdue", "today", "week", "later", "undated"]


def group_of(issue, day):
    if issue.due == "":
        return "undated"
    distance = values.days_between(day, issue.due)
    if distance < 0:
        return "overdue"
    if distance == 0:
        return "today"
    if distance <= 7:
        return "week"
    return "later"


def issue_line(project, issue, day):
    line = "  #" + str(issue.number) + " "
    if issue.due != "":
        line += issue.due + " "
    line += or_none(issue.owner) + ": " + issue.title
    if issue.due != "" and issue.due < day:
        line += " (" + str(values.days_between(issue.due, day)) + " days late)"
    waiting = project.open_needs(issue.needs)
    if len(waiting) > 0:
        line += " (waits for " + values.id_list(waiting) + ")"
    return line


def agenda(folder, query, day):
    project = load(folder)
    issues = [issue for issue in find(project, query) if not issue.is_closed()]
    issues.sort(key=lambda issue: (issue.due, issue.priority, issue.number))
    lines = []
    for group in GROUPS:
        members = [issue for issue in issues if group_of(issue, day) == group]
        if len(members) > 0:
            lines.append(group + ":")
            lines.extend([issue_line(project, issue, day) for issue in members])
    return lines if len(lines) > 0 else ["nothing to do"]
