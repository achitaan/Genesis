"""Issues found, counted by group."""
from ..values import PRIORITIES, STATUSES
from .output import number_list


# Each grouping: (the groups of a project, the groups of an issue).
GROUPINGS = {
    "status": (lambda p: STATUSES, lambda i: [i.status]),
    "priority": (lambda p: PRIORITIES, lambda i: [str(i.priority)]),
    "owner": (lambda p: [*p.people, "none"], lambda i: [i.owner or "none"]),
    "label": (lambda p: [*p.labels, "none"], lambda i: i.labels or ["none"]),
}


def board(project, issues, by):
    """issues must be in order of their ids."""
    groups_of_project, groups_of_issue = GROUPINGS[by]
    print(project.name)
    for group in groups_of_project(project):
        numbers = [i.id for i in issues if group in groups_of_issue(i)]
        suffix = f" ({number_list(numbers)})" if numbers else ""
        print(f"{group}: {len(numbers)}{suffix}")
