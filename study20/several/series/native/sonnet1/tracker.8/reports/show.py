"""The formats of `show`."""

from forms import NONE
from model import Issue, Project, join_ids
from reports.issue_json import issue_with_events
from worktime import format_time


def _fields(project: Project, issue: Issue) -> list[tuple[str, str]]:
    """The names and looks of the fields below the title."""
    needs = [f"#{number} {project.issue(number).status}" for number in issue.needs]
    fields = [
        ("status", issue.status),
        ("priority", str(issue.priority)),
        ("owner", issue.owner_or_none()),
        ("due", issue.due or NONE),
        ("labels", ", ".join(issue.labels_or_none())),
        ("needs", ", ".join(needs) or NONE),
        ("needed by", join_ids(project.needed_by(issue)) or NONE),
        ("worked", format_time(issue.minutes())),
    ]
    for field in project.fields:
        fields.append((field.name, issue.values.get(field.name, NONE)))
    return fields


def _show_text(project: Project, issue: Issue) -> list[str]:
    mark = " (archived)" if issue.archived else ""
    lines = [f"#{issue.number} {issue.title}{mark}"]
    for name, value in _fields(project, issue):
        lines.append(f"{name}: {value}")
    lines.append("")
    for event in issue.events:
        lines.append(f"{event.day} {event.person}: {event.text}")
    return lines


def _show_markdown(project: Project, issue: Issue) -> list[str]:
    mark = ", archived" if issue.archived else ""
    heading = f"# {issue.title} (#{issue.number}{mark})"
    lines = [heading, "", "| Field | Value |", "| --- | --- |"]
    for name, value in _fields(project, issue):
        lines.append(f"| {name} | {value} |")
    day = ""
    for event in issue.events:
        if event.day != day:
            day = event.day
            lines.extend(["", f"## {day}", ""])
        lines.append(f"- **{event.person}** {event.text}")
    return lines


def show_issue(project: Project, issue: Issue, form: str) -> list[str]:
    if form == "json":
        return [issue_with_events(project, issue)]
    if form == "markdown":
        return _show_markdown(project, issue)
    return _show_text(project, issue)
