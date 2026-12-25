"""The commands that move issues into the archive and back: archive and restore."""
import sys

from commands.checks import Refused, check_exists
from model.issue import Issue
from model.store import Store, move_issue
from request import Request


def may_be_archived(store: Store, issue: Issue, before: str) -> bool:
    if issue.archived or not issue.closed() or issue.updated() >= before:
        return False
    return not any([issue.number in other.needs and not other.closed()
                    for other in store.issues])


def archive(store: Store, request: Request) -> int:
    chosen = [issue for issue in store.issues
              if may_be_archived(store, issue, request.before)]
    names = ", ".join(["#" + str(issue.number) for issue in chosen])
    if len(chosen) == 0:
        text = "nothing to archive"
    elif request.dry_run:
        text = "would archive " + names
    else:
        for issue in chosen:
            move_issue(store.folder, issue, True)
        text = "archived " + names
    sys.stdout.write(text + "\n")
    return 0


def restore(store: Store, request: Request) -> int:
    for number in request.numbers:
        check_exists(store, number)
        if not store.issue(number).archived:
            raise Refused("#" + str(number) + " is not archived")
    for number in request.numbers:
        move_issue(store.folder, store.issue(number), False)
    for number in request.numbers:
        sys.stdout.write("#" + str(number) + " restored\n")
    return 0
