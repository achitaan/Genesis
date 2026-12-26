"""The text and json forms of a list of changes."""
from changes.change import Change, change_line
from jsontext import json_text


def text_report(changes: list[Change]) -> str:
    if len(changes) == 0:
        return "no changes\n"
    return "".join([change_line(change) + "\n" for change in changes])


def json_report(changes: list[Change]) -> str:
    return json_text([
        {
            "action": change.action,
            "what": change.what,
            "name": change.name,
            "detail": change.detail,
        }
        for change in changes
    ])
