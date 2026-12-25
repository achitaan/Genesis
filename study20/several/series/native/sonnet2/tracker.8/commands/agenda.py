"""The command agenda: the open issues by how soon they are due."""
import sys

from request import Request
from commands.report import found_issues
from model.dates import days_between
from model.issue import Issue
from model.store import Store

GROUPS = ["overdue", "today", "week", "later", "undated"]


def group_of(issue: Issue, day: str) -> str:
    if issue.due == "":
        return "undated"
    ahead = days_between(day, issue.due)
    if ahead < 0:
        return "overdue"
    if ahead == 0:
        return "today"
    if ahead <= 7:
        return "week"
    return "later"


def urgency(issue: Issue) -> str:
    """Orders by due date, then priority, then id."""
    return issue.due + " " + str(issue.priority) + " " + str(issue.number).rjust(6, "0")


def agenda_line(store: Store, issue: Issue, day: str) -> str:
    line = "  #" + str(issue.number) + " "
    if issue.due != "":
        line += issue.due + " "
    line += (issue.owner if issue.owner != "" else "none") + ": " + issue.title
    if issue.due != "" and issue.due < day:
        line += " (" + str(days_between(issue.due, day)) + " days late)"
    waits = store.open_needs(issue)
    if len(waits) > 0:
        line += " (waits for " + ", ".join(waits) + ")"
    return line + "\n"


def agenda(store: Store, request: Request) -> int:
    pending = [issue for issue in found_issues(store, request) if not issue.closed()]
    pending = sorted(pending, key=lambda issue: urgency(issue))
    text = ""
    for group in GROUPS:
        members = [issue for issue in pending if group_of(issue, request.day) == group]
        if len(members) > 0:
            text += group + ":\n"
            for issue in members:
                text += agenda_line(store, issue, request.day)
    if text == "":
        text = "nothing to do\n"
    sys.stdout.write(text)
    return 0
