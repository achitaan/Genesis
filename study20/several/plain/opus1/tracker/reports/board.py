"""Issues in groups, for `board`."""

from values import NONE, PRIORITIES, STATUSES

# For each grouping: the groups of a project, and those an issue stands in.
GROUPINGS = {
    "status": (lambda project: STATUSES, lambda issue: [issue.status]),
    "priority": (lambda project: PRIORITIES, lambda issue: [issue.priority]),
    "owner": (
        lambda project: [*project.people, NONE],
        lambda issue: [issue.owner or NONE],
    ),
    "label": (
        lambda project: [*project.labels, NONE],
        lambda issue: issue.labels or [NONE],
    ),
}


def board_lines(project, issues, grouping):
    """The board of issues, which are sorted by number."""
    groups_of_project, groups_of_issue = GROUPINGS[grouping]
    lines = [project.name]
    for group in groups_of_project(project):
        members = [f"#{issue.id}" for issue in issues if group in groups_of_issue(issue)]
        names = f" ({', '.join(members)})" if members else ""
        lines.append(f"{group}: {len(members)}{names}")
    return lines
