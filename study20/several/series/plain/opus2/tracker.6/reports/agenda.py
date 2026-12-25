"""The report of `agenda`: what has to be done next."""

from project.issue import Issue, or_none
from project.store import Store
from project.values import days_between
from queries.sorting import SortKey, sort_issues

GROUPS = ["overdue", "today", "week", "later", "undated"]
DAYS_IN_WEEK = 7


def agenda_report(store: Store, issues: list[Issue], day: str) -> str:
    unfinished = [issue for issue in issues if not issue.is_closed()]
    keys = [SortKey("due", False), SortKey("priority", False)]
    ordered = sort_issues(store.project, unfinished, keys)
    lines: list[str] = []
    for group in GROUPS:
        members = [issue for issue in ordered if group_of(issue, day) == group]
        if members:
            lines.append(group + ":")
            lines.extend([agenda_line(store, issue, day) for issue in members])
    if not lines:
        return "nothing to do\n"
    return "\n".join(lines) + "\n"


def group_of(issue: Issue, day: str) -> str:
    if issue.due == "":
        return "undated"
    days_left = days_between(day, issue.due)
    if days_left < 0:
        return "overdue"
    if days_left == 0:
        return "today"
    return "week" if days_left <= DAYS_IN_WEEK else "later"


def agenda_line(store: Store, issue: Issue, day: str) -> str:
    line = f"  #{issue.number}"
    if issue.due != "":
        line += " " + issue.due
    line += f" {or_none(issue.owner)}: {issue.title}"
    if group_of(issue, day) == "overdue":
        line += f" ({days_between(issue.due, day)} days late)"
    waiting = store.open_needs(issue)
    if waiting:
        line += " (waits for " + ", ".join([f"#{number}" for number in waiting]) + ")"
    return line
