"""The form of project.txt."""

from custom import CustomField, is_field_name, read_kind
from fileform import field_line, field_value, require, text_value
from forms import is_name
from model import Project
from workflow import DEFAULT_STEPS, are_steps

OWN_FIELD_START = "field "
STEPS = "steps"


def _names_value(line: str, name: str) -> list[str]:
    """A list of different people or labels."""
    value = field_value(line, name)
    if not value:
        return []
    names = value.split(", ")
    require(all(is_name(part) for part in names) and len(set(names)) == len(names))
    return names


def _steps_value(line: str) -> list[str]:
    """The line of the steps, which the file has only if they are not the usual."""
    steps = field_value(line, STEPS).split(", ")
    require(are_steps(steps) and steps != DEFAULT_STEPS)
    return steps


def _own_field(line: str) -> CustomField:
    """A line `field NAME: KIND`."""
    require(line.startswith(OWN_FIELD_START))
    name, _, kind = line[len(OWN_FIELD_START) :].partition(": ")
    require(is_field_name(name))
    result = read_kind(name, kind)
    require(result is not None and result.definition() == kind)
    return result


def parse_project(lines: list[str]) -> Project:
    require(len(lines) >= 3)
    name = text_value(lines[0], "name")
    people = _names_value(lines[1], "people")
    require(len(people) > 0)
    labels = _names_value(lines[2], "labels")
    steps = list(DEFAULT_STEPS)
    rest = lines[3:]
    if rest and rest[0].startswith(f"{STEPS}:"):
        steps = _steps_value(rest[0])
        rest = rest[1:]
    fields = [_own_field(line) for line in rest]
    require(len({field.name for field in fields}) == len(fields))
    return Project(name, people, labels, [], fields, steps)


def project_lines(project: Project) -> list[str]:
    lines = [
        field_line("name", project.name),
        field_line("people", ", ".join(project.people)),
        field_line("labels", ", ".join(project.labels)),
    ]
    if project.steps != DEFAULT_STEPS:
        lines.append(field_line(STEPS, ", ".join(project.steps)))
    for field in project.fields:
        lines.append(field_line(OWN_FIELD_START + field.name, field.definition()))
    return lines
