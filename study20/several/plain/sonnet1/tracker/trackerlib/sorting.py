"""The order of a list of issues."""
from .errors import UsageError
from .values import STATUSES, parts

KEYS = {
    "id": lambda i: i.id,
    "title": lambda i: i.title.lower(),
    "status": lambda i: STATUSES.index(i.status),
    "priority": lambda i: i.priority,
    "owner": lambda i: i.owner,
    "created": lambda i: i.created,
    "updated": lambda i: i.updated,
}


def parse_sort(text):
    """[(key function, descending)]."""
    result = []
    for part in parts(text):
        name, colon, direction = part.partition(":")
        if name not in KEYS or (colon and direction != "desc"):
            raise UsageError("unknown sort key " + part)
        result.append((KEYS[name], bool(colon)))
    return result


def sort(issues, order):
    result = sorted(issues, key=lambda i: i.id)
    # stable sorts, the least important first
    for key, descending in reversed(order):
        result.sort(key=key, reverse=descending)
    return result
