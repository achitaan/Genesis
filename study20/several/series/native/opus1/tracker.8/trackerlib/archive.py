"""The commands archive and restore, which move issues between the two folders."""
from trackerlib import store
from trackerlib import values
from trackerlib.errors import refused


def can_be_archived(project, issue, before):
    """Whether an issue is closed, old enough and not needed by one that is not closed."""
    if issue.archived or not issue.is_closed() or issue.updated() >= before:
        return False
    for number in project.needed_by(issue.number):
        if not project.issue(number).is_closed():
            return False
    return True


def archive(folder, before, dry_run):
    project = store.load(folder)
    numbers = [issue.number for issue in project.issues if can_be_archived(project, issue, before)]
    if len(numbers) == 0:
        return ["nothing to archive"]
    if dry_run:
        return ["would archive " + values.id_list(numbers)]
    store.move_to_archive(folder, numbers)
    return ["archived " + values.id_list(numbers)]


def restore(folder, numbers):
    project = store.load(folder)
    for number in numbers:
        project.check_issue(number)
        if not project.issue(number).archived:
            raise refused("#" + str(number) + " is not archived")
    store.move_from_archive(folder, numbers)
    return ["#" + str(number) + " restored" for number in numbers]
