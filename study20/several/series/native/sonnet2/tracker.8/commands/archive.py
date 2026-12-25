"""The commands archive and restore."""
import sys

from commands.rules import Refused
from model.issue import Issue, join_ids
from model.store import Store, move_issue
from request import Request


def hashed(issues: list[Issue]) -> str:
    return ", ".join(["#" + str(issue.number) for issue in issues])


def still_needed(store: Store) -> set[int]:
    """The issues that an issue needs which is not closed."""
    needed: set[int] = set()
    for issue in store.issues:
        if not issue.closed():
            for number in issue.needs:
                needed.add(number)
    return needed


def archive(store: Store, request: Request) -> int:
    needed = still_needed(store)
    due = [issue for issue in store.issues
           if issue.closed() and not issue.archived
           and issue.updated() < request.before and issue.number not in needed]
    if len(due) == 0:
        sys.stdout.write("nothing to archive\n")
    elif request.dry_run:
        sys.stdout.write("would archive " + hashed(due) + "\n")
    else:
        for issue in due:
            move_issue(store, issue, True)
        sys.stdout.write("archived " + hashed(due) + "\n")
    return 0


def restore(store: Store, request: Request) -> int:
    for number in request.numbers:
        if not store.find(number):
            raise Refused("no issue " + str(number))
        if not store.issue(number).archived:
            raise Refused("#" + str(number) + " is not archived")
    for number in request.numbers:
        move_issue(store, store.issue(number), False)
        sys.stdout.write("#" + str(number) + " restored\n")
    return 0
