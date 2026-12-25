"""The agenda: what has to be done next."""

from dates import days_between
from model import Issue, Project, join_ids

GROUPS = ["overdue", "today", "week", "later", "undated"]
DAYS_OF_A_WEEK = 7


def _group(issue: Issue, day: str) -> str:
    if not issue.due:
        return "undated"
    ahead = days_between(day, issue.due)
    if ahead < 0:
        return "overdue"
    if ahead == 0:
        return "today"
    if ahead <= DAYS_OF_A_WEEK:
        return "week"
    return "later"


def _urgency(issue: Issue) -> tuple[str, int, int]:
    """The order within a group, in which all or none have a due date."""
    return (issue.due, issue.priority, issue.number)


def _line(project: Project, issue: Issue, group: str, day: str) -> str:
    line = f"  #{issue.number}"
    if issue.due:
        line += f" {issue.due}"
    line += f" {issue.owner_or_none()}: {issue.title}"
    if group == "overdue":
        line += f" ({days_between(issue.due, day)} days late)"
    open_needs = project.open_needs(issue)
    if open_needs:
        line += f" (waits for {join_ids(open_needs)})"
    return line


def agenda(project: Project, issues: list[Issue], day: str) -> list[str]:
    waiting = [issue for issue in issues if not issue.is_closed()]
    waiting.sort(key=_urgency)
    lines: list[str] = []
    for group in GROUPS:
        members = [issue for issue in waiting if _group(issue, day) == group]
        if members:
            lines.append(f"{group}:")
            lines.extend([_line(project, issue, group, day) for issue in members])
    return lines or ["nothing to do"]
