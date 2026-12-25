"""The board: the issues in groups."""

from values import NONE, PRIORITIES, STATUSES, show_ids

# For each way of grouping the groups of a project, and those that an issue stands under.
GROUPINGS = {
    "status": (lambda project: STATUSES, lambda issue: [issue.status]),
    "priority": (lambda project: PRIORITIES, lambda issue: [issue.priority]),
    "owner": (lambda project: project.people + [NONE], lambda issue: [issue.owner or NONE]),
    "label": (lambda project: project.labels + [NONE], lambda issue: issue.labels or [NONE]),
}


def board_text(project, issues, grouping):
    """The board of these issues, which are given in the order of their IDs."""
    groups_of_project, groups_of_issue = GROUPINGS[grouping]
    members = {group: [] for group in groups_of_project(project)}
    for issue in issues:
        for group in groups_of_issue(issue):
            members[group].append(issue.id)
    lines = [project.name]
    for group, ids in members.items():
        lines.append(f"{group}: {len(ids)}" + (f" ({show_ids(ids)})" if ids else ""))
    return "\n".join(lines)
