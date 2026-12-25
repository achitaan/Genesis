"""The command history: the events of the whole project."""
import sys

from commands.checks import check_person
from commands.columns import columns
from commands.json_text import event_list
from commands.report import found_issues
from model.dates import in_range
from model.issue import Event, Issue
from model.store import Store
from model.worktime import event_minutes, format_time
from request import Request


def kept_events(store: Store, request: Request) -> list[tuple[Issue, Event]]:
    """By day, then issue, then place in the file; filtered as asked."""
    entries = [(issue, event)
               for issue in found_issues(store, request)
               for event in issue.events
               if (request.person == "" or event.person == request.person)
               and in_range(event.day, request.first_day, request.last_day)]
    entries.sort(key=lambda entry: (entry[1].day, entry[0].number))
    if request.last > 0:
        entries = entries[-request.last:]
    return entries


def text_form(entries: list[tuple[Issue, Event]]) -> str:
    text = ""
    day = ""
    for issue, event in entries:
        if event.day != day:
            if day != "":
                text += "\n"
            day = event.day
            text += day + "\n"
        text += "  #" + str(issue.number) + " " + event.person + ": " + event.text + "\n"
    if day != "":
        text += "\n"
    return text + str(len(entries)) + " events\n"


def markdown_form(name: str, entries: list[tuple[Issue, Event]]) -> str:
    text = "# " + name + "\n"
    day = ""
    for issue, event in entries:
        if event.day != day:
            day = event.day
            text += "\n## " + day + "\n\n"
        text += ("- **" + event.person + "** #" + str(issue.number) + " "
                 + issue.title + ": " + event.text + "\n")
    return text


def kind_of(event: Event) -> int:
    """The column of the summary that counts it: opened, changed or said."""
    if event.text == "opened":
        return 0
    if event.text.startswith("says "):
        return 2
    return 1


def summary_form(people: list[str], entries: list[tuple[Issue, Event]]) -> str:
    counts = {person: [0, 0, 0] for person in people}
    worked = {person: 0 for person in people}
    totals = [0, 0, 0]
    total_worked = 0
    for _, event in entries:
        minutes = event_minutes(event.text)
        if minutes is not None:
            worked[event.person] = worked.get(event.person, 0) + minutes
            total_worked += minutes
            continue
        kind = kind_of(event)
        if event.person in counts:
            counts[event.person][kind] += 1
        totals[kind] += 1
    rows = [["PERSON", "OPENED", "CHANGED", "SAID", "WORKED"]]
    for person in people:
        rows.append([person] + [str(count) for count in counts[person]]
                    + [format_time(worked[person])])
    rows.append(["total"] + [str(count) for count in totals]
                + [format_time(total_worked)])
    return columns(rows)


def history(store: Store, request: Request) -> int:
    if request.person != "":
        check_person(store, request.person)
    entries = kept_events(store, request)
    if request.format == "json":
        text = event_list(entries) + "\n"
    elif request.format == "markdown":
        text = markdown_form(store.project.name, entries)
    elif request.format == "summary":
        text = summary_form(store.project.people, entries)
    else:
        text = text_form(entries)
    sys.stdout.write(text)
    return 0
