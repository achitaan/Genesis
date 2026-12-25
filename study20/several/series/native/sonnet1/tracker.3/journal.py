"""The events of many issues, in the order in which they happened."""

from dataclasses import dataclass

from model import Event, Issue


@dataclass
class Entry:
    issue: Issue
    event: Event


def _moment(entry: Entry) -> tuple[str, int]:
    return (entry.event.day, entry.issue.number)


def entries(issues: list[Issue]) -> list[Entry]:
    """By day, then by issue, then as in the file."""
    result = [Entry(issue, event) for issue in issues for event in issue.events]
    # Sorting keeps the events of one issue and day in the order of the file.
    result.sort(key=_moment)
    return result


def keep(found: list[Entry], person: str, first_day: str, last_day: str, last: int) -> list[Entry]:
    """Empty texts and the number 0 set no limit."""
    result: list[Entry] = []
    for entry in found:
        if person and entry.event.person != person:
            continue
        if first_day and entry.event.day < first_day:
            continue
        if last_day and entry.event.day > last_day:
            continue
        result.append(entry)
    if last and len(result) > last:
        return result[-last:]
    return result
