"""The commands that move closed issues to the archive and back."""

from errors import Refused
from model import Issue, Project, join_ids
from store import load_project, move_issue


def _can_be_archived(project: Project, issue: Issue, before: str) -> bool:
    if issue.archived or not issue.is_closed() or issue.updated() >= before:
        return False
    return all(project.issue(number).is_closed() for number in project.needed_by(issue))


def archive(folder: str, before: str, dry_run: bool) -> None:
    project = load_project(folder)
    chosen = [issue for issue in project.issues if _can_be_archived(project, issue, before)]
    if not chosen:
        print("nothing to archive")
        return
    if not dry_run:
        for issue in chosen:
            move_issue(folder, issue.number, True)
    numbers = join_ids([issue.number for issue in chosen])
    verb = "would archive" if dry_run else "archived"
    print(f"{verb} {numbers}")


def restore(folder: str, numbers: list[int]) -> None:
    project = load_project(folder)
    for number in numbers:
        if not project.has_issue(number):
            raise Refused(f"no issue {number}")
        if not project.issue(number).archived:
            raise Refused(f"#{number} is not archived")
    for number in numbers:
        move_issue(folder, number, False)
        print(f"#{number} restored")
