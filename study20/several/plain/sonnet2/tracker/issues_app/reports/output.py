"""Shared pieces of the reports."""
import json

from ..values import join


def number_list(numbers):
    return join(f"#{number}" for number in numbers)


def as_record(issue):
    """The issue as a json object, without its events."""
    return {
        "id": issue.id,
        "title": issue.title,
        "status": issue.status,
        "priority": issue.priority,
        "owner": issue.owner,
        "labels": issue.labels,
        "needs": issue.needs,
        "created": issue.created,
        "updated": issue.updated,
    }


def print_json(data):
    print(json.dumps(data, indent=2, ensure_ascii=False))
