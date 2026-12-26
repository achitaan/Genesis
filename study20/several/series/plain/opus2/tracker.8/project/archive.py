"""Which issues go to the archive, and which come back."""

from errors import Refusal
from project.issue import Issue
from project.store import Store


def issues_to_archive(store: Store, day: str) -> list[Issue]:
    """Closed issues not updated since that day that no unfinished issue needs."""
    needed: set[int] = set()
    for issue in store.issues:
        if not issue.is_closed():
            needed.update(issue.needs)
    result: list[Issue] = []
    for issue in store.issues:
        finished = issue.is_closed() and issue.updated() < day
        if finished and not issue.archived and issue.number not in needed:
            result.append(issue)
    return result


def issues_to_restore(store: Store, numbers: list[int]) -> list[Issue]:
    issues: list[Issue] = []
    for number in numbers:
        issue = store.issue(number)
        if not issue.archived:
            raise Refusal(f"#{number} is not archived")
        issues.append(issue)
    return issues
