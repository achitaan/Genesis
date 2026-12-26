"""The agenda: what is to be done next, by due date."""

from datetime import date

from model import ids
from values import show_or_none

WEEK = 7
GROUPS = ["overdue", "today", "week", "later", "undated"]


def _distance(due, today):
    """Days from today to the due date, below 0 if it is over."""
    return (date.fromisoformat(due) - date.fromisoformat(today)).days


def _group(issue, today):
    if not issue.due:
        return "undated"
    distance = _distance(issue.due, today)
    if distance < 0:
        return "overdue"
    if distance == 0:
        return "today"
    return "week" if distance <= WEEK else "later"


def _line(project, issue, today):
    words = [f"  #{issue.id}"]
    if issue.due:
        words.append(issue.due)
    words.append(f"{show_or_none(issue.owner)}: {issue.title}")
    if issue.due and issue.due < today:
        words.append(f"({-_distance(issue.due, today)} days late)")
    waiting = project.open_needs(issue)
    if waiting:
        words.append(f"(waits for {ids(waiting)})")
    return " ".join(words)


def lines(project, issues, today):
    issues = sorted((issue for issue in issues if not issue.closed),
                    key=lambda issue: (issue.due, issue.priority, issue.id))
    printed = []
    for group in GROUPS:
        members = [issue for issue in issues if _group(issue, today) == group]
        if members:
            printed.append(f"{group}:")
            printed += [_line(project, issue, today) for issue in members]
    return printed or ["nothing to do"]
