"""The order that --sort asks for."""
from trackerlib import values

SORT_KEYS = ["id", "title", "status", "priority", "owner", "due", "created", "updated", "worked"]


def sort_value(issue, key):
    """A value that sorts as the issue does by one of SORT_KEYS."""
    if key == "id":
        return issue.number
    if key == "title":
        return issue.title.lower()
    if key == "status":
        return values.STATUSES.index(issue.status)
    if key == "priority":
        return issue.priority
    if key == "owner":
        return issue.owner
    if key == "due":
        return (issue.due == "", issue.due)
    if key == "created":
        return issue.created()
    if key == "worked":
        return issue.minutes()
    return issue.updated()


def own_sort_value(issue, field):
    """The same for an own field: issues without a value come last."""
    value = issue.field_text(field.name)
    if value == "":
        return (1,)
    return (0, field.rank(value))


def sort_issues(project, issues, keys):
    """`keys` are (name, descending) pairs, the first deciding first."""
    fields = {name: project.known_field(name) for name, _ in keys if name not in SORT_KEYS}
    result = list(issues)
    for name, descending in reversed(keys):
        # The sort is stable: equal issues keep their order, also in reverse.
        if name in fields:
            result.sort(key=lambda issue: own_sort_value(issue, fields[name]), reverse=descending)
        else:
            result.sort(key=lambda issue: sort_value(issue, name), reverse=descending)
    return result
