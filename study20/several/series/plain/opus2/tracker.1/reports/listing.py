"""The report of `list`."""

from project.issue import Issue, or_none
from reports.issuejson import issues_as_json

HEADINGS = ["ID", "PRI", "STATUS", "OWNER", "TITLE"]
CSV_HEADING = "id,title,status,priority,owner,due,labels,needs,created,updated"


def list_report(issues: list[Issue], style: str) -> str:
    if style == "json":
        return issues_as_json(issues)
    if style == "csv":
        return as_csv(issues)
    return as_table(issues)


def as_table(issues: list[Issue]) -> str:
    count = f"{len(issues)} issues\n"
    if not issues:
        return count
    rows = [HEADINGS]
    for issue in issues:
        owner = or_none(issue.owner)
        rows.append([str(issue.number), issue.priority, issue.status, owner, issue.title])
    last = len(HEADINGS) - 1
    widths = [max([len(row[column]) for row in rows]) for column in range(last)]
    lines: list[str] = []
    for row in rows:
        cells = [row[column].ljust(widths[column]) for column in range(last)]
        cells.append(row[last])
        lines.append("  ".join(cells) + "\n")
    return "".join(lines) + count


def as_csv(issues: list[Issue]) -> str:
    lines = [CSV_HEADING]
    for issue in issues:
        values = [
            str(issue.number), issue.title, issue.status, issue.priority, issue.owner,
            issue.due, issue.field("labels"), issue.field("needs"), issue.created(),
            issue.updated(),
        ]
        lines.append(",".join([csv_field(value) for value in values]))
    return "\n".join(lines) + "\n"


def csv_field(value: str) -> str:
    if "," in value or '"' in value:
        return '"' + value.replace('"', '""') + '"'
    return value
