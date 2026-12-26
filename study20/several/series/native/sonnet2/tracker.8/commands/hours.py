"""The command hours: reports the time spent."""
import sys

from request import Request
from commands.layout import columns
from commands.report import found_issues
from model.issue import Event, Issue
from model.store import Store
from model.times import time_text


class Spent:
    """One event with work, together with its issue."""

    def __init__(self, issue: Issue, event: Event):
        self.issue = issue
        self.event = event


def found_work(store: Store, request: Request) -> list[Spent]:
    found: list[Spent] = []
    for issue in found_issues(store, request):
        for event in issue.events:
            if event.minutes() == 0:
                continue
            if request.first_day != "" and event.day < request.first_day:
                continue
            if request.last_day != "" and event.day > request.last_day:
                continue
            found.append(Spent(issue, event))
    return found


def keys_of(spent: Spent, group: str) -> list[str]:
    """The groups that an event counts in."""
    if group == "person":
        return [spent.event.person]
    if group == "issue":
        return ["#" + str(spent.issue.number)]
    if group == "month":
        return [spent.event.day[:7]]
    return spent.issue.labels if len(spent.issue.labels) > 0 else ["none"]


def group_order(store: Store, group: str, found: list[Spent]) -> list[str]:
    """All groups that may be shown, in the order of the report."""
    if group == "person":
        return store.project.people
    if group == "issue":
        return ["#" + str(issue.number) for issue in store.issues]
    if group == "month":
        return sorted({spent.event.day[:7] for spent in found})
    return store.project.labels + ["none"]


def total_minutes(found: list[Spent]) -> int:
    total = 0
    for spent in found:
        total += spent.event.minutes()
    return total


def hours_report(store: Store, request: Request, found: list[Spent]) -> str:
    group = request.group
    members: dict[str, list[Spent]] = {}
    for spent in found:
        for key in keys_of(spent, group):
            if key not in members:
                members[key] = []
            members[key].append(spent)
    shown = [key for key in group_order(store, group, found) if key in members]
    if request.format == "csv":
        text = group + ",events,minutes\n"
        for key in shown:
            text += (key + "," + str(len(members[key])) + ","
                     + str(total_minutes(members[key])) + "\n")
        return text
    if len(found) == 0:
        return "no work\n"
    rows: list[list[str]] = [[group.upper(), "EVENTS", "TIME"]]
    for key in shown:
        rows.append([key, str(len(members[key])), time_text(total_minutes(members[key]))])
    rows.append(["total", str(len(found)), time_text(total_minutes(found))])
    return columns(rows)


def hours(store: Store, request: Request) -> int:
    sys.stdout.write(hours_report(store, request, found_work(store, request)))
    return 0
