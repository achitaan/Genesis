"""The report of `list`."""

from project.files import Project
from project.issue import Issue, or_none
from reports.issuejson import issues_as_json
from reports.table import table_lines

HEADINGS = ["ID", "PRI", "STATUS", "OWNER", "TITLE"]
CSV_HEADING = "id,title,status,priority,owner,due,labels,needs,created,updated,minutes"


def list_report(project: Project, issues: list[Issue], style: str) -> str:
    if style == "json":
        return issues_as_json(project, issues)
    if style == "csv":
        return as_csv(project, issues)
    return as_table(issues)


def as_table(issues: list[Issue]) -> str:
    count = f"{len(issues)} issues\n"
    if not issues:
        return count
    rows = [HEADINGS]
    for issue in issues:
        owner = or_none(issue.owner)
        rows.append([str(issue.number), issue.priority, issue.status, owner, issue.title])
    return "\n".join(table_lines(rows)) + "\n" + count


def as_csv(project: Project, issues: list[Issue]) -> str:
    names = [field.name for field in project.fields]
    lines = [",".join([CSV_HEADING] + names)]
    for issue in issues:
        values = [
            str(issue.number), issue.title, issue.status, issue.priority, issue.owner,
            issue.due, issue.field("labels"), issue.field("needs"), issue.created(), issue.updated(),
            str(issue.minutes()),
        ]
        values.extend([issue.field(name) for name in names])
        lines.append(",".join([csv_field(value) for value in values]))
    return "\n".join(lines) + "\n"


def csv_field(value: str) -> str:
    if "," in value or '"' in value:
        return '"' + value.replace('"', '""') + '"'
    return value
