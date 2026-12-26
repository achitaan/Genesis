"""Reading and writing the folder of a project."""
import os

from trackerlib import values
from trackerlib.errors import Failure
from trackerlib.errors import refused
from trackerlib.fields import parse_field
from trackerlib.model import DEFAULT_STEPS
from trackerlib.model import FIELDS
from trackerlib.model import Event
from trackerlib.model import Issue
from trackerlib.model import Project


def project_path(folder):
    return folder + "/project.txt"


def issue_path(folder, number):
    return folder + "/" + str(number).zfill(4) + ".txt"


def archive_folder(folder):
    return folder + "/archive"


def read_lines(path):
    """The lines of a file that ends with a newline, or None."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            content = handle.read()
    except OSError:
        return None
    if not content.endswith("\n"):
        return None
    return content[:-1].split("\n")


def field_value(line, name, may_be_empty):
    """The value of a `name: value` line, or None if the line is not one."""
    if may_be_empty and line == name + ":":
        return ""
    start = name + ": "
    if not line.startswith(start):
        return None
    value = line[len(start):]
    if value == "":
        return None
    return value


def parse_field_line(line):
    """The own field that a line of project.txt defines, or None."""
    start = "field "
    pieces = line.split(": ", 1)
    if not line.startswith(start) or len(pieces) != 2:
        return None
    field = parse_field(pieces[0][len(start):], pieces[1])
    if field is None or field.kind_text() != pieces[1]:
        return None
    return field


def parse_steps_line(line):
    """The steps in a line of project.txt, or None."""
    text = field_value(line, "steps", False)
    steps = None if text is None else values.parse_steps(text)
    if steps is None or steps == DEFAULT_STEPS or ", ".join(steps) != text:
        return None
    return steps


def parse_project(lines):
    if len(lines) < 3:
        return None
    name = field_value(lines[0], "name", False)
    people_text = field_value(lines[1], "people", False)
    labels_text = field_value(lines[2], "labels", True)
    if name is None or people_text is None or labels_text is None:
        return None
    people = values.parse_names(people_text)
    labels = values.parse_names(labels_text)
    if values.normalize(name) != name or people is None or labels is None:
        return None
    if len(people) == 0 or len(set(people)) != len(people) or len(set(labels)) != len(labels):
        return None
    project = Project(name, people, labels)
    rest = lines[3:]
    if len(rest) > 0 and rest[0].startswith("steps:"):
        steps = parse_steps_line(rest[0])
        if steps is None:
            return None
        project.steps = steps
        rest = rest[1:]
    for line in rest:
        field = parse_field_line(line)
        if field is None or project.field(field.name) is not None:
            return None
        project.fields.append(field)
    return project


def parse_event(line):
    day = line[0:10]
    if not values.is_date(day) or line[10:11] != " ":
        return None
    pieces = line[11:].split(": ", 1)
    if len(pieces) != 2 or not values.is_name(pieces[0]) or pieces[1] == "":
        return None
    event = Event(day, pieces[0], pieces[1])
    if event.minutes == -1:
        return None
    return event


def parse_own_values(issue, lines, fields):
    """Read the own fields at the start of `lines`; returns their number, or -1."""
    count = 0
    for field in fields:
        if count < len(lines) and lines[count].startswith(field.name + ":"):
            value = field_value(lines[count], field.name, False)
            if value is None or field.accept(value) != value:
                return -1
            issue.set_own(field.name, value)
            count += 1
    return count


def parse_issue(all_lines, number, project):
    lines = list(all_lines)
    due = ""
    if len(lines) > 4 and lines[4].startswith("due:"):
        due_text = field_value(lines.pop(4), "due", False)
        if due_text is None or not values.is_date(due_text):
            return None
        due = due_text
    if len(lines) < 8:
        return None
    title = field_value(lines[0], "title", False)
    status = field_value(lines[1], "status", False)
    priority_text = field_value(lines[2], "priority", False)
    owner = field_value(lines[3], "owner", True)
    labels_text = field_value(lines[4], "labels", True)
    needs_text = field_value(lines[5], "needs", True)
    if title is None or status is None or priority_text is None:
        return None
    if owner is None or labels_text is None or needs_text is None:
        return None
    priority = values.parse_priority(priority_text)
    labels = values.parse_labels(labels_text)
    needs = values.parse_ids(needs_text)
    if values.normalize(title) != title or status not in project.statuses() or priority == 0:
        return None
    if labels is None or needs is None or (owner != "" and not values.is_name(owner)):
        return None
    issue = Issue(number, title)
    issue.status = status
    issue.priority = priority
    issue.owner = owner
    issue.due = due
    issue.labels = labels
    issue.needs = needs
    count = parse_own_values(issue, lines[6:], project.fields)
    if count == -1 or len(lines) < 8 + count or lines[6 + count] != "":
        return None
    for line in lines[7 + count:]:
        event = parse_event(line)
        if event is None:
            return None
        issue.events.append(event)
    return issue


def broken(path):
    return Failure(3, "broken " + path)


def load(folder):
    path = project_path(folder)
    if not os.path.exists(path):
        raise Failure(3, "no project in " + folder)
    lines = read_lines(path)
    project = None if lines is None else parse_project(lines)
    if project is None:
        raise broken(path)
    number = 1
    while True:
        path = issue_path(folder, number)
        archived = not os.path.exists(path)
        if archived:
            path = issue_path(archive_folder(folder), number)
            if not os.path.exists(path):
                break
        lines = read_lines(path)
        issue = None if lines is None else parse_issue(lines, number, project)
        if issue is None:
            raise broken(path)
        issue.archived = archived
        project.issues.append(issue)
        number += 1
    return project


def write_file(path, lines):
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("".join([line + "\n" for line in lines]))
    except OSError:
        raise refused("cannot write " + path)


def field_line(name, value):
    if value == "":
        return name + ":"
    return name + ": " + value


def save_issue(folder, project, issue):
    lines = []
    for name in FIELDS:
        text = issue.field_text(name)
        if name != "due" or text != "":
            lines.append(field_line(name, text))
    for field in project.fields:
        text = issue.field_text(field.name)
        if text != "":
            lines.append(field_line(field.name, text))
    lines.append("")
    lines.extend([event.line() for event in issue.events])
    write_file(issue_path(folder, issue.number), lines)


def save_issues(folder, project, issues):
    for issue in issues:
        save_issue(folder, project, issue)


def move_issues(source, target, numbers):
    """Move the files of issues to another folder as they are."""
    try:
        os.makedirs(target, exist_ok=True)
        for number in numbers:
            os.rename(issue_path(source, number), issue_path(target, number))
    except OSError:
        raise refused("cannot write " + target)


def move_to_archive(folder, numbers):
    move_issues(folder, archive_folder(folder), numbers)


def move_from_archive(folder, numbers):
    move_issues(archive_folder(folder), folder, numbers)


def save_project(folder, project):
    lines = [
        field_line("name", project.name),
        field_line("people", ", ".join(project.people)),
        field_line("labels", ", ".join(project.labels)),
    ]
    if project.steps != DEFAULT_STEPS:
        lines.append(field_line("steps", ", ".join(project.steps)))
    lines.extend([field_line("field " + field.name, field.kind_text()) for field in project.fields])
    write_file(project_path(folder), lines)


def create_project(folder, project):
    path = project_path(folder)
    if os.path.exists(path):
        raise refused(folder + " has a project")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        raise refused("cannot write " + path)
    save_project(folder, project)
