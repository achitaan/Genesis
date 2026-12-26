"""What show, list and board print."""
import json


def to_lines(lines):
    return "".join(line + "\n" for line in lines)


def to_json(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def as_object(issue):
    """An issue as in json, without its events."""
    return {"id": issue.id, "title": issue.title, "status": issue.status,
            "priority": issue.priority, "owner": issue.owner,
            "labels": issue.labels, "needs": issue.needs,
            "created": issue.created, "updated": issue.updated}
