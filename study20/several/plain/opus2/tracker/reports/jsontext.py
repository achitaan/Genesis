"""Issues as JSON."""

import json


def issue_object(issue):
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


def json_text(value):
    return json.dumps(value, indent=2, ensure_ascii=False)
