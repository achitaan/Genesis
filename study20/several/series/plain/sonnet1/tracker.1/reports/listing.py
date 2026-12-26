"""The formats of `list`."""

from model import Issue, join_numbers
from reports.issue_json import issue_without_events
from reports.jsontext import json_list

TABLE_HEADING = ["ID", "PRI", "STATUS", "OWNER", "TITLE"]
CSV_HEADING = "id,title,status,priority,owner,due,labels,needs,created,updated"
COLUMN_GAP = "  "


def _list_table(issues: list[Issue]) -> list[str]:
    count_line = f"{len(issues)} issues"
    if not issues:
        return [count_line]
    rows = [TABLE_HEADING]
    for issue in issues:
        priority = str(issue.priority)
        rows.append(
            [str(issue.number), priority, issue.status, issue.owner_or_none(), issue.title]
        )
    last = len(TABLE_HEADING) - 1
    widths = [max([len(row[column]) for row in rows]) for column in range(last)]
    lines: list[str] = []
    for row in rows:
        parts = [row[column].ljust(widths[column]) for column in range(last)]
        parts.append(row[last])
        lines.append(COLUMN_GAP.join(parts))
    lines.append(count_line)
    return lines


def _csv_value(text: str) -> str:
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def _list_csv(issues: list[Issue]) -> list[str]:
    lines = [CSV_HEADING]
    for issue in issues:
        values = [
            str(issue.number),
            issue.title,
            issue.status,
            str(issue.priority),
            issue.owner,
            issue.due,
            ", ".join(issue.labels),
            join_numbers(issue.needs),
            issue.created(),
            issue.updated(),
        ]
        lines.append(",".join([_csv_value(value) for value in values]))
    return lines


def list_issues(issues: list[Issue], form: str) -> list[str]:
    if form == "json":
        return [json_list([issue_without_events(issue) for issue in issues])]
    if form == "csv":
        return _list_csv(issues)
    return _list_table(issues)
