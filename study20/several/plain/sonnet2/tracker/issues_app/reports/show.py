"""One issue in full."""
from itertools import groupby

from ..store import format_event
from ..values import join
from .output import as_record, number_list, print_json


def _fields(tracker, issue):
    needs = join(f"#{n} {tracker.issues[n].status}" if n in tracker.issues else f"#{n}"
                 for n in issue.needs)
    fields = [
        ("status", issue.status),
        ("priority", issue.priority),
        ("owner", issue.owner),
        ("labels", join(issue.labels)),
        ("needs", needs),
        ("needed by", number_list(tracker.needed_by(issue))),
    ]
    return [(name, value or "none") for name, value in fields]


def text(tracker, issue):
    print(f"#{issue.id} {issue.title}")
    for name, value in _fields(tracker, issue):
        print(f"{name}: {value}")
    print()
    for event in issue.events:
        print(format_event(event))


def markdown(tracker, issue):
    print(f"# {issue.title} (#{issue.id})")
    print()
    print("| Field | Value |")
    print("| --- | --- |")
    for name, value in _fields(tracker, issue):
        print(f"| {name} | {value} |")
    for day, events in groupby(issue.events, key=lambda event: event.day):
        print()
        print(f"## {day}")
        print()
        for event in events:
            print(f"- **{event.person}** {event.text}")


def as_json(tracker, issue):
    record = as_record(issue)
    record["events"] = [event._asdict() for event in issue.events]
    print_json(record)


FORMATS = {"text": text, "markdown": markdown, "json": as_json}
