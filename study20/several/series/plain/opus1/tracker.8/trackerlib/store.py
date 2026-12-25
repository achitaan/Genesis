"""Reading and writing the folder of a project."""
import os

from trackerlib import values
from trackerlib.errors import Failure
from trackerlib.errors import refused
from trackerlib.model import Event
from trackerlib.model import Issue
from trackerlib.model import Project
from trackerlib.ownfields import is_field_name
from trackerlib.ownfields import parse_kind
from trackerlib.worktime import is_valid_event
from trackerlib.workflow import Workflow
from trackerlib.workflow import parse_steps

FIELDS = ["title", "status", "priority", "owner", "due", "labels", "needs"]
# Fields whose line is left out when they are empty.
OPTIONAL_FIELDS = ["due"]


def project_path(folder):
    return folder + "/project.txt"


def issue_path(folder, number):
    return folder + "/" + str(number).zfill(4) + ".txt"


def archive_folder(folder):
    return folder + "/archive"


def find_issue_file(folder, number):
    """The path of an issue and whether it is archived; the path is None without a file."""
    for place, archived in [(folder, False), (archive_folder(folder), True)]:
        path = issue_path(place, number)
        if os.path.exists(path):
            return path, archived
    return None, False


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
    own_start = 3
    if len(lines) > 3 and lines[3].startswith("steps:"):
        project.workflow = parse_workflow(lines[3])
        if project.workflow is None:
            return None
        own_start = 4
    for line in lines[own_start:]:
        field = parse_own_field(line)
        if field is None or project.field(field.name) is not None:
            return None
        project.fields.append(field)
    return project


def parse_workflow(line):
    """The workflow of a line `steps: S, S`, or None."""
    text = field_value(line, "steps", False)
    steps = None if text is None else parse_steps(text)
    if steps is None or ", ".join(steps) != text or Workflow(steps).is_default():
        return None
    return Workflow(steps)


def parse_own_field(line):
    """The field of a line `field NAME: KIND`, or None."""
    pieces = line.split(": ", 1)
    if len(pieces) != 2 or not pieces[0].startswith("field "):
        return None
    name = pieces[0][len("field "):]
    if not is_field_name(name):
        return None
    field = parse_kind(name, pieces[1])
    if field is None or field.kind_text() != pieces[1]:
        return None
    return field


def parse_event(line):
    day = line[0:10]
    if not values.is_date(day) or line[10:11] != " ":
        return None
    pieces = line[11:].split(": ", 1)
    if len(pieces) != 2 or not values.is_name(pieces[0]) or pieces[1] == "":
        return None
    if not is_valid_event(pieces[1]):
        return None
    return Event(day, pieces[0], pieces[1])


def take_optional(lines, position, name, tidy):
    """Remove the line of an optional field from `lines`, if it is at `position`.

    Returns its value, "" without such a line, or None if the value is not
    in the form that `tidy` gives it."""
    if position >= len(lines) or not lines[position].startswith(name + ":"):
        return ""
    value = field_value(lines.pop(position), name, False)
    if value is None or tidy(value) != value:
        return None
    return value


def tidy_date(text):
    return text if values.is_date(text) else None


def take_own_fields(lines, project):
    """Remove the lines of the own fields; their values, or None."""
    own = {}
    for field in project.fields:
        value = take_optional(lines, 6, field.name, field.tidied)
        if value is None:
            return None
        if value != "":
            own[field.name] = value
    return own


def parse_issue(lines, number, project):
    lines = list(lines)
    due = take_optional(lines, 4, "due", tidy_date)
    own = take_own_fields(lines, project)
    if due is None or own is None or len(lines) < 8 or lines[6] != "":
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
    if values.normalize(title) != title or status not in project.workflow.statuses or priority == 0:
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
    issue.own = own
    for line in lines[7:]:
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
    path, archived = find_issue_file(folder, number)
    while path is not None:
        lines = read_lines(path)
        issue = None if lines is None else parse_issue(lines, number, project)
        if issue is None:
            raise broken(path)
        issue.archived = archived
        project.issues.append(issue)
        number += 1
        path, archived = find_issue_file(folder, number)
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
        value = issue.field_text(name)
        if value != "" or name not in OPTIONAL_FIELDS:
            lines.append(field_line(name, value))
    for field in project.fields:
        if field.name in issue.own:
            lines.append(field_line(field.name, issue.own[field.name]))
    lines.append("")
    lines.extend([event.line() for event in issue.events])
    write_file(issue_path(folder, issue.number), lines)


def save_project(folder, project):
    lines = [
        field_line("name", project.name),
        field_line("people", ", ".join(project.people)),
        field_line("labels", ", ".join(project.labels)),
    ]
    if not project.workflow.is_default():
        lines.append(field_line("steps", ", ".join(project.workflow.steps)))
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


def move_file(source, target):
    try:
        os.rename(source, target)
    except OSError:
        raise refused("cannot write " + target)


def move_to_archive(folder, number):
    place = archive_folder(folder)
    try:
        os.makedirs(place, exist_ok=True)
    except OSError:
        raise refused("cannot write " + place)
    move_file(issue_path(folder, number), issue_path(place, number))


def move_from_archive(folder, number):
    move_file(issue_path(archive_folder(folder), number), issue_path(folder, number))
