"""The board: the issues found, in groups."""

from custom import CHOICE, is_field_name
from errors import Refused, UsageError
from forms import NONE, PRIORITIES
from model import Issue, Project, join_ids


BUILT_IN_GROUPINGS = ["status", "priority", "owner", "label"]


def read_grouping(text: str) -> str:
    """The value of --by, which may name an own field."""
    if text not in BUILT_IN_GROUPINGS and not is_field_name(text):
        raise UsageError(f"cannot group by {text!r}")
    return text


def check_grouping(project: Project, field: str) -> None:
    if field in BUILT_IN_GROUPINGS:
        return
    own = project.own_field(field)
    if own is None:
        raise Refused(f"unknown field {field}")
    if own.kind != CHOICE:
        raise Refused(f"cannot group by {field}")


def _groups(project: Project, field: str) -> list[str]:
    if field == "status":
        return project.statuses()
    if field == "priority":
        return PRIORITIES
    if field == "owner":
        return project.people + [NONE]
    if field == "label":
        return project.labels + [NONE]
    return project.own_field(field).words + [NONE]


def _groups_of(issue: Issue, field: str) -> list[str]:
    if field == "status":
        return [issue.status]
    if field == "priority":
        return [str(issue.priority)]
    if field == "owner":
        return [issue.owner_or_none()]
    if field == "label":
        return issue.labels_or_none()
    return [issue.custom.get(field, NONE)]


def board(project: Project, issues: list[Issue], field: str) -> list[str]:
    lines = [project.name]
    for group in _groups(project, field):
        numbers = [issue.number for issue in issues if group in _groups_of(issue, field)]
        if numbers:
            lines.append(f"{group}: {len(numbers)} ({join_ids(numbers)})")
        else:
            lines.append(f"{group}: 0")
    return lines
