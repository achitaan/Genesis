"""Sorting issues by the keys of --sort."""

from errors import UsageError
from values import STATUSES, split_list

DESCENDING = ":desc"

_KEYS = {
    "id": lambda issue: issue.id,
    "title": lambda issue: issue.title.lower(),
    "status": lambda issue: STATUSES.index(issue.status),
    "priority": lambda issue: issue.priority,
    "owner": lambda issue: issue.owner,
    "created": lambda issue: issue.created,
    "updated": lambda issue: issue.updated,
}


def parse_sort_keys(text):
    """Pairs of a key and whether its order is the opposite one."""
    keys = [(part.removesuffix(DESCENDING), part.endswith(DESCENDING)) for part in split_list(text)]
    if not keys or any(name not in _KEYS for name, _ in keys):
        raise UsageError(f"wrong sort keys {text!r}")
    return keys


def sort_issues(issues, keys):
    """The issues, given by ID, sorted by the first key, then the next; the rest by ID."""
    result = list(issues)
    for name, descending in reversed(keys):
        result.sort(key=_KEYS[name], reverse=descending)
    return result
