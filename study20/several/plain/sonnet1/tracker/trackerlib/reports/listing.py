"""A list of issues."""
from ..model import join_list
from . import as_object, to_json, to_lines

_CSV_COLUMNS = ("id", "title", "status", "priority", "owner", "labels",
                "needs", "created", "updated")


def _table(issues):
    total = "%d issues" % len(issues)
    if not issues:
        return to_lines([total])
    rows = [("ID", "PRI", "STATUS", "OWNER", "TITLE")]
    rows += [(str(i.id), str(i.priority), i.status, i.owner or "none", i.title)
             for i in issues]
    widths = [max(len(row[n]) for row in rows) for n in range(4)]
    lines = ["  ".join([cell.ljust(width)
                        for cell, width in zip(row, widths)] + [row[4]])
             for row in rows]
    return to_lines(lines + [total])


def _cell(value):
    if isinstance(value, list):
        value = join_list(value)
    value = str(value)
    if "," in value or '"' in value:
        return '"%s"' % value.replace('"', '""')
    return value


def _csv(issues):
    lines = [",".join(_CSV_COLUMNS)]
    for issue in issues:
        data = as_object(issue)
        lines.append(",".join(_cell(data[name]) for name in _CSV_COLUMNS))
    return to_lines(lines)


def render(issues, style):
    if style == "json":
        return to_json([as_object(i) for i in issues])
    if style == "csv":
        return _csv(issues)
    return _table(issues)
