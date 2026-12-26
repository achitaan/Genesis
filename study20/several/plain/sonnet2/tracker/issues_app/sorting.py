"""The --sort option."""
from .errors import UsageError
from .values import STATUSES, split_list

_KEYS = {
    "id": lambda issue: issue.id,
    "title": lambda issue: issue.title.lower(),
    "status": lambda issue: STATUSES.index(issue.status),
    "priority": lambda issue: issue.priority,
    "owner": lambda issue: issue.owner,  # "" (nobody) comes first
    "created": lambda issue: issue.created,
    "updated": lambda issue: issue.updated,
}


def parse_sort(text):
    """A list of (key function, descending)."""
    order = []
    for part in split_list(text):
        name, separator, direction = part.partition(":")
        if name not in _KEYS or (separator and direction != "desc"):
            raise UsageError(f"wrong sort key {part}")
        order.append((_KEYS[name], bool(separator)))
    return order


def sort_issues(issues, order):
    """Stable sorts from the last key to the first; ties end up by id."""
    result = sorted(issues, key=_KEYS["id"])
    for key, descending in reversed(order):
        result.sort(key=key, reverse=descending)
    return result
