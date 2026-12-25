"""The command agenda: what has to be done next, in groups by due date."""
from trackerlib import values
from trackerlib.matching import find
from trackerlib.reports import or_none
from trackerlib.store import load

GROUPS = ["overdue", "today", "week", "later", "undated"]


def group_of(issue, today):
    """The name of the group in which an issue stands on the day `today`."""
    if issue.due == "":
        return "undated"
    if issue.due < today:
        return "overdue"
    if issue.due == today:
        return "today"
    if values.day_number(issue.due) - values.day_number(today) <= 7:
        return "week"
    return "later"


def sort_text(issue):
    """A text that sorts by due date, then priority, then number."""
    return issue.due + " " + str(issue.priority) + " " + str(issue.number).zfill(6)


def issue_line(project, issue, group, today):
    line = "  #" + str(issue.number) + " "
    if issue.due != "":
        line += issue.due + " "
    line += or_none(issue.owner) + ": " + issue.title
    if group == "overdue":
        late = values.day_number(today) - values.day_number(issue.due)
        line += " (" + str(late) + " days late)"
    waiting = project.open_needs(issue.needs)
    if len(waiting) > 0:
        line += " (waits for " + values.id_list(waiting) + ")"
    return line


def agenda(folder, query, today):
    project = load(folder)
    issues = [issue for issue in find(project, query, False) if not issue.is_closed()]
    order = sorted([(sort_text(issues[position]), position) for position in range(len(issues))])
    lines = []
    for group in GROUPS:
        members = [issues[position] for text, position in order if group_of(issues[position], today) == group]
        if len(members) > 0:
            lines.append(group + ":")
            lines.extend([issue_line(project, issue, group, today) for issue in members])
    if len(lines) == 0:
        return ["nothing to do"]
    return lines
