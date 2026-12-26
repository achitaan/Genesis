"""The report of `agenda`."""

from project.dates import day_number
from project.issue import Issue, or_none
from project.store import Store
from queries.sorting import SortKey, sort_issues

GROUPS = ["overdue", "today", "week", "later", "undated"]
DAYS_OF_WEEK = 7


def agenda_report(store: Store, issues: list[Issue], day: str) -> str:
    waiting = [issue for issue in issues if not issue.is_closed()]
    ordered = sort_issues(store.project, waiting, [SortKey("due", False), SortKey("priority", False)])
    lines: list[str] = []
    for group in GROUPS:
        members = [issue for issue in ordered if agenda_group(issue, day) == group]
        if members:
            lines.append(group + ":")
        for issue in members:
            lines.append("  " + agenda_line(store, issue, day))
    if not lines:
        return "nothing to do\n"
    return "\n".join(lines) + "\n"


def agenda_group(issue: Issue, day: str) -> str:
    if issue.due == "":
        return "undated"
    days = day_number(issue.due) - day_number(day)
    if days < 0:
        return "overdue"
    if days == 0:
        return "today"
    return "week" if days <= DAYS_OF_WEEK else "later"


def agenda_line(store: Store, issue: Issue, day: str) -> str:
    line = f"#{issue.number} "
    if issue.due != "":
        line += issue.due + " "
    line += or_none(issue.owner) + ": " + issue.title
    if issue.due != "" and issue.due < day:
        line += f" ({day_number(day) - day_number(issue.due)} days late)"
    needs = store.open_needs(issue)
    if needs:
        line += " (waits for " + ", ".join([f"#{number}" for number in needs]) + ")"
    return line
