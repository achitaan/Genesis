"""Issues as json."""

import json


def issue_data(issue):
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


def issue_data_with_events(issue):
    events = [
        {"day": event.day, "person": event.person, "text": event.text}
        for event in issue.events
    ]
    return {**issue_data(issue), "events": events}


def json_lines(data):
    return json.dumps(data, indent=2, ensure_ascii=False).split("\n")
