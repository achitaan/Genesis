"""The command agenda: the issues that are not closed, by due date."""
import sys

from commands.report import found_issues
from model.dates import days_between
from model.issue import Issue
from model.store import Store
from request import Request

GROUPS = ["overdue", "today", "week", "later", "undated"]


def group_of(issue: Issue, day: str) -> str:
    if issue.due == "":
        return "undated"
    days = days_between(day, issue.due)
    if days < 0:
        return "overdue"
    if days == 0:
        return "today"
    if days <= 7:
        return "week"
    return "later"


def waiting_for(store: Store, issue: Issue) -> list[str]:
    return ["#" + str(number) for number in issue.needs
            if store.find(number) and not store.issue(number).closed()]


def line(store: Store, issue: Issue, day: str) -> str:
    text = "  #" + str(issue.number)
    if issue.due != "":
        text += " " + issue.due
    text += " " + (issue.owner if issue.owner != "" else "none") + ": " + issue.title
    if group_of(issue, day) == "overdue":
        text += " (" + str(days_between(issue.due, day)) + " days late)"
    waits = waiting_for(store, issue)
    if len(waits) > 0:
        text += " (waits for " + ", ".join(waits) + ")"
    return text + "\n"


def agenda(store: Store, request: Request) -> int:
    pending = [issue for issue in found_issues(store, request) if not issue.closed()]
    pending.sort(key=lambda issue: (issue.due, issue.priority, issue.number))
    text = ""
    for name in GROUPS:
        members = [issue for issue in pending if group_of(issue, request.day) == name]
        if len(members) > 0:
            text += name + ":\n"
            for issue in members:
                text += line(store, issue, request.day)
    sys.stdout.write(text if text != "" else "nothing to do\n")
    return 0
