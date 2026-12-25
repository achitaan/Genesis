"""Reasons for refusing that several commands share."""
from model.store import Store


class Refused(Exception):
    """A rule forbids the command."""


def check_exists(store: Store, number: int) -> None:
    if not store.find(number):
        raise Refused("no issue " + str(number))


def check_person(store: Store, person: str) -> None:
    if person not in store.project.people:
        raise Refused("unknown person " + person)


def check_labels(store: Store, labels: list[str]) -> None:
    for label in labels:
        if label not in store.project.labels:
            raise Refused("unknown label " + label)


def check_status_name(store: Store, status: str) -> None:
    if status not in store.project.statuses():
        raise Refused("unknown status " + status)


def check_due(due: str, created: str) -> None:
    if due != "" and due < created:
        raise Refused("due " + due + " is before " + created)
