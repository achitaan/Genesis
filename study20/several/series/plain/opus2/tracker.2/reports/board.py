"""The report of `board`."""

from project.files import Project
from project.issue import Issue
from project.store import Store
from project.values import NOBODY, PRIORITIES, STATUSES
from queries.conditions import field_values


def group_names(project: Project, field: str) -> list[str]:
    if field == "status":
        return STATUSES
    if field == "priority":
        return PRIORITIES
    if field == "owner":
        return project.people + [NOBODY]
    return project.labels + [NOBODY]


def board_report(store: Store, issues: list[Issue], field: str) -> str:
    lines = [store.project.name]
    for group in group_names(store.project, field):
        numbers: list[str] = []
        for issue in issues:
            if group in field_values(field, issue, store):
                numbers.append(f"#{issue.number}")
        line = f"{group}: {len(numbers)}"
        if numbers:
            line += " (" + ", ".join(numbers) + ")"
        lines.append(line)
    return "\n".join(lines) + "\n"
