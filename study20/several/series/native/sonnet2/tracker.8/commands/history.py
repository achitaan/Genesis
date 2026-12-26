"""The command history: what has happened in the whole project."""
import sys

from request import Request
from commands.rules import check_person
from commands.json_text import block, string
from commands.layout import columns
from commands.report import found_issues
from model.issue import Event, Issue
from model.store import Store
from model.times import time_text


class Entry:
    """One event together with its issue."""

    def __init__(self, issue: Issue, event: Event):
        self.issue = issue
        self.event = event


def wanted(event: Event, request: Request) -> bool:
    if request.person != "" and event.person != request.person:
        return False
    if request.first_day != "" and event.day < request.first_day:
        return False
    return request.last_day == "" or event.day <= request.last_day


def kept_entries(store: Store, request: Request) -> list[Entry]:
    """By day, then issue, then the order of the file."""
    entries: list[Entry] = []
    for issue in found_issues(store, request):
        for event in issue.events:
            if wanted(event, request):
                entries.append(Entry(issue, event))
    entries = sorted(entries, key=lambda entry: entry.event.day)
    if request.last > 0 and len(entries) > request.last:
        entries = entries[len(entries) - request.last:]
    return entries


def history_text(entries: list[Entry]) -> str:
    text = ""
    day = ""
    for entry in entries:
        event = entry.event
        if event.day != day:
            if day != "":
                text += "\n"
            day = event.day
            text += day + "\n"
        text += "  #" + str(entry.issue.number) + " " + event.person + ": " + event.text + "\n"
    if day != "":
        text += "\n"
    return text + str(len(entries)) + " events\n"


def history_markdown(name: str, entries: list[Entry]) -> str:
    text = "# " + name + "\n"
    day = ""
    for entry in entries:
        event = entry.event
        if event.day != day:
            day = event.day
            text += "\n## " + day + "\n\n"
        text += ("- **" + event.person + "** #" + str(entry.issue.number) + " "
                 + entry.issue.title + ": " + event.text + "\n")
    return text


def entry_object(entry: Entry) -> str:
    members = [
        '"day": ' + string(entry.event.day),
        '"issue": ' + str(entry.issue.number),
        '"title": ' + string(entry.issue.title),
        '"person": ' + string(entry.event.person),
        '"text": ' + string(entry.event.text),
    ]
    return block("{", "}", members, "  ")


def history_json(entries: list[Entry]) -> str:
    return block("[", "]", [entry_object(entry) for entry in entries], "") + "\n"


def kind_of(event: Event) -> int:
    """The column of the summary: opened, changed or said; -1 for work."""
    if event.text == "opened":
        return 0
    if event.minutes() > 0:
        return -1
    if event.text.startswith("says "):
        return 2
    return 1


def count_row(name: str, entries: list[Entry]) -> list[str]:
    counts = [0, 0, 0]
    minutes = 0
    for entry in entries:
        kind = kind_of(entry.event)
        if kind >= 0:
            counts[kind] += 1
        minutes += entry.event.minutes()
    return [name] + [str(count) for count in counts] + [time_text(minutes)]


def history_summary(people: list[str], entries: list[Entry]) -> str:
    rows: list[list[str]] = [["PERSON", "OPENED", "CHANGED", "SAID", "WORKED"]]
    for person in people:
        own = [entry for entry in entries if entry.event.person == person]
        rows.append(count_row(person, own))
    rows.append(count_row("total", entries))
    return columns(rows)


def history(store: Store, request: Request) -> int:
    if request.person != "":
        check_person(store, request.person)
    entries = kept_entries(store, request)
    if request.format == "json":
        text = history_json(entries)
    elif request.format == "markdown":
        text = history_markdown(store.project.name, entries)
    elif request.format == "summary":
        people = store.project.people
        text = history_summary(people, entries)
    else:
        text = history_text(entries)
    sys.stdout.write(text)
    return 0
