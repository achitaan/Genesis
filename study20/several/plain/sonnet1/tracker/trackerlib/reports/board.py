"""The issues found, in groups."""
from ..values import STATUSES
from . import to_lines

GROUPINGS = ("status", "priority", "owner", "label")


def _groups(project, by):
    """[(title, test for membership)]."""
    if by == "status":
        return [(s, lambda i, s=s: i.status == s) for s in STATUSES]
    if by == "priority":
        return [(str(p), lambda i, p=p: i.priority == p) for p in range(1, 6)]
    if by == "owner":
        groups = [(p, lambda i, p=p: i.owner == p) for p in project.people]
        return groups + [("none", lambda i: not i.owner)]
    groups = [(n, lambda i, n=n: n in i.labels) for n in project.labels]
    return groups + [("none", lambda i: not i.labels)]


def render(project, issues, by):
    lines = [project.name]
    for title, belongs in _groups(project, by):
        found = sorted(i.id for i in issues if belongs(i))
        line = "%s: %d" % (title, len(found))
        if found:
            line += " (%s)" % ", ".join("#%d" % n for n in found)
        lines.append(line)
    return to_lines(lines)
