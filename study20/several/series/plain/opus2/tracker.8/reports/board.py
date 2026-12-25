"""The report of `board`."""

from errors import Refusal
from project.files import Project
from project.issue import Issue
from project.ownfields import is_field_name
from project.rules import require_own_field
from project.store import Store
from project.values import NOBODY, PRIORITIES
from queries.conditions import field_values


def check_grouping(project: Project, field: str) -> None:
    """Refuses a field of the project's own that has no list of values."""
    if not is_field_name(field):
        return
    if not require_own_field(project, field).kind.choices:
        raise Refusal("cannot group by " + field)


def group_names(project: Project, field: str) -> list[str]:
    if field == "status":
        return project.statuses()
    if field == "priority":
        return PRIORITIES
    if field == "owner":
        return project.people + [NOBODY]
    if field == "label":
        return project.labels + [NOBODY]
    return require_own_field(project, field).kind.choices + [NOBODY]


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
