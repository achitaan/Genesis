"""The agenda: the issues that are not closed, by how soon they are due."""

from dates import days_between
from model import Issue, Project, join_ids

GROUPS = ["overdue", "today", "week", "later", "undated"]
DAYS_OF_WEEK_GROUP = 7


def _group(issue: Issue, day: str) -> str:
    if not issue.due:
        return "undated"
    days = days_between(day, issue.due)
    if days < 0:
        return "overdue"
    if days == 0:
        return "today"
    return "week" if days <= DAYS_OF_WEEK_GROUP else "later"


def _line(project: Project, issue: Issue, day: str) -> str:
    due = f"{issue.due} " if issue.due else ""
    line = f"  #{issue.number} {due}{issue.owner_or_none()}: {issue.title}"
    if _group(issue, day) == "overdue":
        line += f" ({days_between(issue.due, day)} days late)"
    open_needs = project.open_needs(issue)
    if open_needs:
        line += f" (waits for {join_ids(open_needs)})"
    return line


def agenda(project: Project, issues: list[Issue], day: str) -> list[str]:
    waiting = [issue for issue in issues if not issue.is_closed()]
    waiting.sort(key=lambda issue: (issue.due, issue.priority, issue.number))
    lines: list[str] = []
    for group in GROUPS:
        members = [issue for issue in waiting if _group(issue, day) == group]
        if members:
            lines.append(f"{group}:")
            lines.extend(_line(project, issue, day) for issue in members)
    return lines or ["nothing to do"]
