"""Lists of issues, for `list`."""

from reports.data import issue_data, json_lines
from values import NONE, join_list

HEADINGS = ("ID", "PRI", "STATUS", "OWNER", "TITLE")


def _table(issues):
    count = f"{len(issues)} issues"
    if not issues:
        return [count]
    rows = [HEADINGS]
    for issue in issues:
        owner = issue.owner or NONE
        rows.append((str(issue.id), str(issue.priority), issue.status, owner, issue.title))
    widths = [max(map(len, column)) for column in zip(*rows)]
    widths[-1] = 0
    lines = [
        "  ".join(entry.ljust(width) for entry, width in zip(row, widths))
        for row in rows
    ]
    return [*lines, count]


def _csv_value(value):
    text = join_list(value) if isinstance(value, list) else str(value)
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def _csv(issues):
    lines = ["id,title,status,priority,owner,labels,needs,created,updated"]
    for issue in issues:
        lines.append(",".join(map(_csv_value, issue_data(issue).values())))
    return lines


def _json(issues):
    return json_lines([issue_data(issue) for issue in issues])


FORMATS = {"table": _table, "csv": _csv, "json": _json}


def list_lines(issues, form):
    return FORMATS[form](issues)
