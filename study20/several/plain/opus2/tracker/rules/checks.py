"""Rules that several commands share."""

from errors import Refused


def require_issue(project, number):
    """The issue with this ID."""
    if not project.has_issue(number):
        raise Refused(f"no issue {number}")
    return project.issue(number)


def require_person(project, person):
    if person not in project.people:
        raise Refused(f"unknown person {person}")


def require_labels(project, labels):
    for label in labels:
        if label not in project.labels:
            raise Refused(f"unknown label {label}")


def require_change_allowed(project, number, person, day):
    """The issue, if this person may record something for it on this day."""
    issue = require_issue(project, number)
    require_person(project, person)
    if day < issue.updated:
        raise Refused(f"#{number} was changed on {issue.updated}")
    return issue
