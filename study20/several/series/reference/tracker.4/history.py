"""What has happened in the project: the events of many issues in one order."""

from itertools import groupby

from reports import as_json, columns

KINDS = ["opened", "changed", "said"]


def _kind(event):
    if event.text == "opened":
        return "opened"
    return "said" if event.text.startswith("says ") else "changed"


def collect(issues, person=None, first=None, end=None, last=None):
    """The chosen events as (issue, event), the earliest first."""
    found = [(issue, event) for issue in issues for event in issue.events
             if (not person or event.person == person)
             and (not first or event.day >= first) and (not end or event.day <= end)]
    found.sort(key=lambda entry: (entry[1].day, entry[0].id))
    return found[-last:] if last else found


def _days(entries):
    return groupby(entries, key=lambda entry: entry[1].day)


def text(project, entries):
    lines = []
    for day, found in _days(entries):
        lines.append(day)
        lines += [f"  #{issue.id} {event.person}: {event.text}" for issue, event in found]
        lines.append("")
    return lines + [f"{len(entries)} events"]


def markdown(project, entries):
    lines = [f"# {project.name}"]
    for day, found in _days(entries):
        lines += ["", f"## {day}", ""]
        lines += [f"- **{event.person}** #{issue.id} {issue.title}: {event.text}"
                  for issue, event in found]
    return lines


def json_list(project, entries):
    return as_json([{"day": event.day, "issue": issue.id, "title": issue.title,
                     "person": event.person, "text": event.text} for issue, event in entries])


def summary(project, entries):
    counts = {person: dict.fromkeys(KINDS, 0) for person in project.people}
    for _, event in entries:
        counts[event.person][_kind(event)] += 1
    rows = [["PERSON"] + [kind.upper() for kind in KINDS]]
    rows += [[person] + [str(count) for count in found.values()]
             for person, found in counts.items()]
    totals = [sum(found[kind] for found in counts.values()) for kind in KINDS]
    return columns(rows + [["total"] + [str(total) for total in totals]])


FORMATS = {"text": text, "markdown": markdown, "json": json_list, "summary": summary}
