"""The order of lists of issues."""

from values import STATUSES, split_list

KEYS = {
    "id": lambda issue: issue.id,
    "title": lambda issue: issue.title.lower(),
    "status": lambda issue: STATUSES.index(issue.status),
    "priority": lambda issue: issue.priority,
    "owner": lambda issue: issue.owner,
    "created": lambda issue: issue.created,
    "updated": lambda issue: issue.updated,
}


def parse_sorting(text):
    """Reads KEY,KEY...; returns pairs of a key and whether it is reversed."""
    sorting = []
    for part in split_list(text):
        name = part.removesuffix(":desc")
        if name not in KEYS:
            raise ValueError(f"not a key to sort by: {part!r}")
        sorting.append((name, name != part))
    return sorting


def sort_issues(issues, sorting):
    """What is equal by all keys is sorted by id."""
    issues = sorted(issues, key=KEYS["id"])
    for name, reverse in reversed(sorting):
        issues.sort(key=KEYS[name], reverse=reverse)  # keeps the order of equal ones
    return issues
