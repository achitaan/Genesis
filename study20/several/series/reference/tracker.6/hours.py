"""Reports of the time spent on issues."""

from reports import columns
from values import show_time

# grouping: groups of one entry (issue, event)
GROUPINGS = {
    "person": lambda issue, event: [event.person],
    "issue": lambda issue, event: [issue.id],
    "label": lambda issue, event: issue.labels or ["none"],
    "month": lambda issue, event: [event.day[:7]],
}


def _groups(project, by, entries):
    """[group, number of events, minutes] for each group with work, in order."""
    found = {}
    for issue, event in entries:
        for group in GROUPINGS[by](issue, event) if event.minutes else []:
            count = found.setdefault(group, [0, 0])
            count[0] += 1
            count[1] += event.minutes
    order = {"person": project.people, "label": project.labels + ["none"]}.get(by, sorted(found))
    return [[f"#{group}" if by == "issue" else group, *found[group]]
            for group in order if group in found]


def table(project, by, entries):
    groups = _groups(project, by, entries)
    if not groups:
        return ["no work"]
    times = [event.minutes for _, event in entries if event.minutes]
    return columns([[by.upper(), "EVENTS", "TIME"]] + [
        [name, str(count), show_time(total)]
        for name, count, total in [*groups, ["total", len(times), sum(times)]]])


def csv(project, by, entries):
    groups = _groups(project, by, entries)
    return [f"{by},events,minutes"] + [",".join(str(part) for part in group) for group in groups]


FORMATS = {"table": table, "csv": csv}
