"""The report of `show`."""

from project.files import format_event
from project.issue import Issue, or_none
from project.store import Store
from project.worktime import format_time
from reports.issuejson import issue_as_json


def show_report(store: Store, issue: Issue, style: str) -> str:
    if style == "json":
        return issue_as_json(store.project, issue)
    if style == "markdown":
        return as_markdown(store, issue)
    return as_text(store, issue)


def described_fields(store: Store, issue: Issue) -> list[tuple[str, str]]:
    needs = [f"#{number} {store.issue(number).status}" for number in issue.needs]
    needed_by = [f"#{number}" for number in store.needed_by(issue)]
    fields = [
        ("status", issue.status),
        ("priority", issue.priority),
        ("owner", or_none(issue.owner)),
        ("due", or_none(issue.due)),
        ("labels", or_none(issue.field("labels"))),
        ("needs", or_none(", ".join(needs))),
        ("needed by", or_none(", ".join(needed_by))),
        ("worked", format_time(issue.minutes())),
    ]
    for field in store.project.fields:
        fields.append((field.name, or_none(issue.field(field.name))))
    return fields


def as_text(store: Store, issue: Issue) -> str:
    lines = [f"#{issue.number} {issue.title}" + (" (archived)" if issue.archived else "")]
    for name, value in described_fields(store, issue):
        lines.append(name + ": " + value)
    lines.append("")
    lines.extend([format_event(event) for event in issue.events])
    return "\n".join(lines) + "\n"


def as_markdown(store: Store, issue: Issue) -> str:
    number = f"#{issue.number}" + (", archived" if issue.archived else "")
    lines = [f"# {issue.title} ({number})", "", "| Field | Value |", "| --- | --- |"]
    for name, value in described_fields(store, issue):
        lines.append(f"| {name} | {value} |")
    day = ""
    for event in issue.events:
        if event.day != day:
            day = event.day
            lines.extend(["", "## " + day, ""])
        lines.append(f"- **{event.person}** {event.text}")
    return "\n".join(lines) + "\n"
