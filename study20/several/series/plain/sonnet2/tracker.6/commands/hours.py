"""The command hours: the time of the events with work, by groups."""
import sys

from commands.columns import columns
from commands.report import found_issues
from model.dates import in_range
from model.issue import Event, Issue
from model.store import Store
from model.worktime import event_minutes, format_time
from request import Request

# An event with work: its issue, itself and its minutes.
Work = tuple[Issue, Event, int]


def work_done(store: Store, request: Request) -> list[Work]:
    found: list[Work] = []
    for issue in found_issues(store, request):
        for event in issue.events:
            minutes = event_minutes(event.text)
            if minutes is not None and in_range(event.day, request.first_day,
                                                request.last_day):
                found.append((issue, event, minutes))
    return found


def groups_of(work: Work, grouping: str) -> list[str]:
    issue, event, _ = work
    if grouping == "person":
        return [event.person]
    if grouping == "issue":
        return ["#" + str(issue.number)]
    if grouping == "label":
        return issue.labels if len(issue.labels) > 0 else ["none"]
    return [event.day[:7]]


def group_order(store: Store, grouping: str, done: list[Work]) -> list[str]:
    """All groups there can be, in the order in which they are shown."""
    if grouping == "person":
        return store.project.people
    if grouping == "issue":
        return ["#" + str(issue.number) for issue in store.issues]
    if grouping == "label":
        return store.project.labels + ["none"]
    return sorted(set([event.day[:7] for _, event, _ in done]))


def totals(store: Store, grouping: str, done: list[Work]) -> list[tuple[str, int, int]]:
    """Name, number of events and minutes of every group with work."""
    sums: dict[str, list[int]] = {}
    for work in done:
        for name in groups_of(work, grouping):
            entry = sums.setdefault(name, [0, 0])
            entry[0] += 1
            entry[1] += work[2]
    return [(name, sums[name][0], sums[name][1])
            for name in group_order(store, grouping, done) if name in sums]


def hours(store: Store, request: Request) -> int:
    done = work_done(store, request)
    groups = totals(store, request.group, done)
    if request.format == "csv":
        text = request.group + ",events,minutes\n"
        for name, count, minutes in groups:
            text += name + "," + str(count) + "," + str(minutes) + "\n"
    elif len(done) == 0:
        text = "no work\n"
    else:
        rows = [[request.group.upper(), "EVENTS", "TIME"]]
        for name, count, minutes in groups:
            rows.append([name, str(count), format_time(minutes)])
        everything = sum([minutes for _, _, minutes in done])
        rows.append(["total", str(len(done)), format_time(everything)])
        text = columns(rows)
    sys.stdout.write(text)
    return 0
