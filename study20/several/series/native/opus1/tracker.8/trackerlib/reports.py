"""The commands that only read: show, list and board."""
import json

from trackerlib import values
from trackerlib.errors import refused
from trackerlib.matching import find
from trackerlib.store import load
from trackerlib.tables import table
from trackerlib.worktime import time_text

GROUPINGS = ["status", "priority", "owner", "label"]
SORT_KEYS = ["id", "title", "status", "priority", "owner", "due", "created", "updated", "worked"]


def as_json(value):
    return json.dumps(value, indent=2, ensure_ascii=False)


def or_none(text):
    return text if text != "" else "none"


def json_object(project, issue):
    value = {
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
        "minutes": issue.worked(),
    }
    for field in project.fields:
        text = issue.field_text(field.name)
        if field.kind == "number" and text != "":
            value[field.name] = int(text)
        else:
            value[field.name] = text
    return value


def shown_fields(project, issue):
    """The (name, value) pairs of the text and markdown forms."""
    needs = ", ".join(["#" + str(number) + " " + project.issue(number).status
                       if project.has_issue(number) else "#" + str(number)
                       for number in issue.needs])
    fields = [
        ("status", issue.status),
        ("priority", str(issue.priority)),
        ("owner", or_none(issue.owner)),
        ("due", or_none(issue.due)),
        ("labels", or_none(", ".join(issue.labels))),
        ("needs", or_none(needs)),
        ("needed by", or_none(values.id_list(project.needed_by(issue.number)))),
        ("worked", time_text(issue.worked())),
    ]
    fields.extend([(field.name, or_none(issue.field_text(field.name))) for field in project.fields])
    return fields


def show_text(project, issue):
    mark = " (archived)" if issue.archived else ""
    lines = ["#" + str(issue.number) + " " + issue.title + mark]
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


def sort_text(project, issue, key):
    """A text that sorts as the issue does by `key`."""
    if key == "id":
        return str(issue.number).zfill(6)
    if key == "title":
        return issue.title.lower()
    if key == "status":
        return str(project.statuses().index(issue.status)).zfill(6)
    if key == "priority":
        return str(issue.priority)
    if key == "owner":
        return issue.owner
    if key == "due":
        return issue.due if issue.due != "" else "none"
    if key == "created":
        return issue.created()
    if key == "updated":
        return issue.updated()
    if key == "worked":
        return str(issue.worked()).zfill(12)
    text = issue.field_text(key)
    if text == "":
        return "none"
    return "+" + project.own_field(key).sort_text(text)  # "+" sorts before "none"


def sort_once(project, issues, key, descending):
    """A stable sort: equal issues keep their order, also when descending."""
    decorated = sorted([(sort_text(project, issues[position], key), position) for position in range(len(issues))])
    groups = []
    last = None
    for text, position in decorated:
        if last is None or text != last:
            groups.append([])
            last = text
        groups[-1].append(issues[position])
    if descending:
        groups.reverse()
    result = []
    for group in groups:
        result.extend(group)
    return result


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
    lines = [",".join(["id,title,status,priority,owner,due,labels,needs,created,updated,minutes"] + names)]
    for issue in issues:
        cells = [
            str(issue.number), issue.title, issue.status, str(issue.priority), issue.owner, issue.due,
            ", ".join(issue.labels), values.number_list(issue.needs), issue.created(), issue.updated(),
            str(issue.worked()),
        ]
        cells.extend([issue.field_text(name) for name in names])
        lines.append(",".join([csv_cell(cell) for cell in cells]))
    return lines


def list_issues(folder, query, with_archived, keys, style):
    """`keys` are (name, descending) pairs, the first deciding first."""
    project = load(folder)
    issues = find(project, query, with_archived)
    for key, descending in keys:
        if key not in SORT_KEYS:
            project.own_field(key)
    for position in range(len(keys) - 1, -1, -1):
        key, descending = keys[position]
        issues = sort_once(project, issues, key, descending)
    if style == "json":
        return [as_json([json_object(project, issue) for issue in issues])]
    if style == "csv":
        return csv_lines(project, issues)
    return table_lines(issues)


def group_line(name, numbers):
    line = name + ": " + str(len(numbers))
    if len(numbers) > 0:
        line += " (" + values.id_list(numbers) + ")"
    return line


def board(folder, query, with_archived, by):
    project = load(folder)
    issues = find(project, query, with_archived)
    if by not in GROUPINGS and project.own_field(by).kind != "choice":
        raise refused("cannot group by " + by)
    lines = [project.name]
    if by == "status":
        for status in project.statuses():
            lines.append(group_line(status, [i.number for i in issues if i.status == status]))
    elif by == "priority":
        for priority in range(1, 6):
            lines.append(group_line(str(priority), [i.number for i in issues if i.priority == priority]))
    elif by == "owner":
        for person in project.people:
            lines.append(group_line(person, [i.number for i in issues if i.owner == person]))
        lines.append(group_line("none", [i.number for i in issues if i.owner == ""]))
    elif by == "label":
        for label in project.labels:
            lines.append(group_line(label, [i.number for i in issues if label in i.labels]))
        lines.append(group_line("none", [i.number for i in issues if len(i.labels) == 0]))
    else:
        for word in project.own_field(by).words:
            lines.append(group_line(word, [i.number for i in issues if i.field_text(by) == word]))
        lines.append(group_line("none", [i.number for i in issues if i.field_text(by) == ""]))
    return lines
