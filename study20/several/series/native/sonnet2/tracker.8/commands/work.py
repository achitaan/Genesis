"""The command work: records time spent on an issue."""
import sys

from request import Request
from commands.change import existing_issue
from commands.rules import Refused
from model.issue import Event
from model.store import Store, save_issue
from model.times import time_minutes, time_text

DAY_MINUTES = 24 * 60


def minutes_on(store: Store, person: str, day: str) -> int:
    """The work of a person on a day, in all issues."""
    total = 0
    for issue in store.issues:
        for event in issue.events:
            if event.person == person and event.day == day:
                total += event.minutes()
    return total


def work(store: Store, request: Request) -> int:
    issue = existing_issue(store, request, request.number)
    spent = time_minutes(request.time)
    if minutes_on(store, request.by, request.day) + spent > DAY_MINUTES:
        raise Refused(request.by + " has more than 24h on " + request.day)
    begun = ""
    if issue.status == "open":
        begun = "status open -> " + store.project.steps[0]
        issue.status = store.project.steps[0]
        issue.events.append(Event(request.day, request.by, begun))
    text = "worked " + request.time
    if request.text != "":
        text += ": " + request.text
    issue.events.append(Event(request.day, request.by, text))
    save_issue(store, issue)
    if begun != "":
        sys.stdout.write("#" + str(issue.number) + " " + begun + "\n")
    sys.stdout.write("#" + str(issue.number) + " worked " + request.time + ", "
                     + time_text(issue.worked()) + " in all\n")
    return 0
