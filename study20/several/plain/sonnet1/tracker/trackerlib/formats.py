"""The text of the files of the store; raises Invalid for other forms."""
from . import values
from .model import Event, Issue, Project, join_list
from .values import Invalid

_FIELDS = ("title", "status", "priority", "owner", "labels", "needs")


def _require(condition):
    if not condition:
        raise Invalid("wrong form")


def _lines(content):
    _require(content.endswith("\n"))
    return content[:-1].split("\n")


def _field(line, name):
    """The value in the line `name: value`, or "" for `name:`."""
    if line == name + ":":
        return ""
    prefix = name + ": "
    _require(line.startswith(prefix))
    value = line[len(prefix):]
    _require(value and value == value.strip())
    return value


def _text(value):
    _require(value and value == values.collapse(value))
    return value


def _list(value, parse):
    """Parts separated by exactly a comma and a space."""
    if not value:
        return []
    return [parse(part) for part in value.split(", ")]


def parse_project(content):
    lines = _lines(content)
    _require(len(lines) == 3)
    name = _text(_field(lines[0], "name"))
    people = _list(_field(lines[1], "people"), values.word)
    labels = _list(_field(lines[2], "labels"), values.word)
    _require(people and len(set(people)) == len(people))
    _require(len(set(labels)) == len(labels))
    return Project(name, people, labels)


def _event(line):
    day, _, rest = line.partition(" ")
    person, colon, text = rest.partition(": ")
    _require(colon)
    return Event(values.date(day), values.word(person), _text(text))


def parse_issue(number, content):
    lines = _lines(content)
    _require(len(lines) >= 8 and lines[6] == "")
    title, status, priority, owner, labels, needs = (
        _field(line, name) for line, name in zip(lines, _FIELDS))
    events = [_event(line) for line in lines[7:]]
    days = [event.day for event in events]
    _require(days == sorted(days))
    return Issue(
        number, _text(title), values.status(status),
        values.priority(priority), owner and values.word(owner),
        sorted(set(_list(labels, values.word))),
        sorted(set(_list(needs, values.number))), events)


def event_line(event):
    return "%s %s: %s" % (event.day, event.person, event.text)


def _field_line(name, value):
    return "%s: %s" % (name, value) if value else name + ":"


def project_text(project):
    lines = [_field_line("name", project.name),
             _field_line("people", join_list(project.people)),
             _field_line("labels", join_list(project.labels))]
    return "".join(line + "\n" for line in lines)


def issue_text(issue):
    fields = (issue.title, issue.status, issue.priority, issue.owner,
              join_list(issue.labels), join_list(issue.needs))
    lines = [_field_line(name, value)
             for name, value in zip(_FIELDS, fields)]
    lines.append("")
    lines += [event_line(event) for event in issue.events]
    return "".join(line + "\n" for line in lines)
