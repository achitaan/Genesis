"""Reasons to refuse something that several commands share."""

from errors import Refused


def check_person(project, person):
    if person not in project.people:
        raise Refused(f"unknown person {person}")


def check_labels(project, labels):
    for label in labels:
        if label not in project.labels:
            raise Refused(f"unknown label {label}")


def find_issue(tracker, number):
    if not tracker.has_issue(number):
        raise Refused(f"no issue {number}")
    return tracker.issue(number)


def find_issue_to_change(tracker, number, person, day):
    """Returns the issue if this person may add an event on this day."""
    issue = find_issue(tracker, number)
    check_person(tracker.project, person)
    if day < issue.updated:
        raise Refused(f"#{number} was changed on {issue.updated}")
    return issue
