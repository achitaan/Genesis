"""The board: the issues found, in groups."""

from forms import NONE, PRIORITIES
from model import Issue, Project, join_ids


def _groups(project: Project, field: str) -> list[str]:
    if project.has_field(field):
        return project.field(field).words + [NONE]
    if field == "status":
        return project.statuses()
    if field == "priority":
        return PRIORITIES
    if field == "owner":
        return project.people + [NONE]
    return project.labels + [NONE]


def _groups_of(project: Project, issue: Issue, field: str) -> list[str]:
    if project.has_field(field):
        return [issue.values.get(field, NONE)]
    if field == "status":
        return [issue.status]
    if field == "priority":
        return [str(issue.priority)]
    if field == "owner":
        return [issue.owner_or_none()]
    return issue.labels_or_none()


def board(project: Project, issues: list[Issue], field: str) -> list[str]:
    lines = [project.name]
    for group in _groups(project, field):
        numbers = [issue.number for issue in issues if group in _groups_of(project, issue, field)]
        if numbers:
            lines.append(f"{group}: {len(numbers)} ({join_ids(numbers)})")
        else:
            lines.append(f"{group}: 0")
    return lines
