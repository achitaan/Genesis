"""Reports about the issues found by a query."""

from reports.jsontext import issue_object, json_text
from values import NONE, show_list

TABLE_HEADING = ("ID", "PRI", "STATUS", "OWNER", "TITLE")


def _table(issues):
    lines = []
    if issues:
        rows = [TABLE_HEADING]
        rows += [(str(i.id), str(i.priority), i.status, i.owner or NONE, i.title) for i in issues]
        widths = [max(map(len, column)) for column in zip(*rows)]
        widths[-1] = 0
        lines = ["  ".join(entry.ljust(width) for entry, width in zip(row, widths)) for row in rows]
    return "\n".join(lines + [f"{len(issues)} issues"])


def _csv(issues):
    lines = ["id,title,status,priority,owner,labels,needs,created,updated"]
    for issue in issues:
        values = issue_object(issue).values()
        lines.append(",".join(_csv_field(show_list(v) if isinstance(v, list) else str(v)) for v in values))
    return "\n".join(lines)


def _csv_field(text):
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def _json(issues):
    return json_text([issue_object(issue) for issue in issues])


LIST_FORMATS = {"table": _table, "csv": _csv, "json": _json}
