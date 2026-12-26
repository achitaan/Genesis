"""The commands show and list."""
from trackerlib import values
from trackerlib.layout import as_json
from trackerlib.layout import or_none
from trackerlib.layout import table
from trackerlib.query import find
from trackerlib.sorting import sort_issues
from trackerlib.store import load
from trackerlib.worktime import time_text

CSV_COLUMNS = ["id", "title", "status", "priority", "owner", "due", "labels", "needs", "created", "updated",
               "minutes"]



def json_object(project, issue):
    result = {
        "id": issue.number,
        "title": issue.title,
        "status": issue.status,
        "priority": issue.priority,
        "owner": issue.owner,
        "due": issue.due,
        "labels": issue.labels,
        "needs": issue.needs,
        "created": issue.created(),
        "updated": issue.updated(),
        "minutes": issue.minutes(),
    }
    for field in project.fields:
        result[field.name] = field.json_value(issue.field_text(field.name))
    return result


def shown_fields(project, issue):
    """The (name, value) pairs of the text and markdown forms."""
    needs = ", ".join(["#" + str(number) + " " + project.issue(number).status
                       if project.has_issue(number) else "#" + str(number)
                       for number in issue.needs])
    shown = [
        ("status", issue.status),
        ("priority", str(issue.priority)),
        ("owner", or_none(issue.owner)),
        ("due", or_none(issue.due)),
        ("labels", or_none(", ".join(issue.labels))),
        ("needs", or_none(needs)),
        ("needed by", or_none(values.id_list(project.needed_by(issue.number)))),
        ("worked", time_text(issue.minutes())),
    ]
    shown.extend([(field.name, or_none(issue.field_text(field.name))) for field in project.fields])
    return shown


def show_text(project, issue):
    lines = ["#" + str(issue.number) + " " + issue.title + (" (archived)" if issue.archived else "")]
    lines.extend([name + ": " + value for name, value in shown_fields(project, issue)])
    lines.append("")
    lines.extend([event.line() for event in issue.events])
    return lines


def show_markdown(project, issue):
    mark = ", archived" if issue.archived else ""
    lines = ["# " + issue.title + " (#" + str(issue.number) + mark + ")", "", "| Field | Value |", "| --- | --- |"]
    lines.extend(["| " + name + " | " + value + " |" for name, value in shown_fields(project, issue)])
    day = ""
    for event in issue.events:
        if event.day != day:
            day = event.day
            lines.extend(["", "## " + day, ""])
        lines.append("- **" + event.person + "** " + event.text)
    return lines


def show_json(project, issue):
    events = [{"day": event.day, "person": event.person, "text": event.text} for event in issue.events]
    value = json_object(project, issue)
    value["events"] = events
    return [as_json(value)]


def show(folder, number, style):
    project = load(folder)
    project.check_issue(number)
    issue = project.issue(number)
    if style == "json":
        return show_json(project, issue)
    if style == "markdown":
        return show_markdown(project, issue)
    return show_text(project, issue)



def table_lines(issues):
    rows = [["ID", "PRI", "STATUS", "OWNER", "TITLE"]]
    for issue in issues:
        rows.append([str(issue.number), str(issue.priority), issue.status, or_none(issue.owner), issue.title])
    lines = table(rows) if len(issues) > 0 else []
    lines.append(str(len(issues)) + " issues")
    return lines


def csv_cell(text):
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def csv_lines(project, issues):
    names = [field.name for field in project.fields]
    lines = [",".join(CSV_COLUMNS + names)]
    for issue in issues:
        cells = [
            str(issue.number), issue.title, issue.status, str(issue.priority), issue.owner,
            issue.due, ", ".join(issue.labels), values.number_list(issue.needs), issue.created(), issue.updated(),
            str(issue.minutes()),
        ]
        cells.extend([issue.field_text(name) for name in names])
        lines.append(",".join([csv_cell(cell) for cell in cells]))
    return lines


def list_issues(folder, query, with_archived, keys, style):
    """`keys` are (name, descending) pairs, the first deciding first."""
    project = load(folder)
    issues = sort_issues(project, find(project, query, with_archived), keys)
    if style == "json":
        return [as_json([json_object(project, issue) for issue in issues])]
    if style == "csv":
        return csv_lines(project, issues)
    return table_lines(issues)
