"""The text and json forms of a list of changes."""
from changes.change import Change, change_line
from jsontext import json_list, json_object, json_string


def text_report(changes: list[Change]) -> str:
    if len(changes) == 0:
        return "no changes\n"
    return "".join([change_line(change) + "\n" for change in changes])


def json_report(changes: list[Change]) -> str:
    elements: list[str] = []
    for change in changes:
        elements.append(json_object([
            ("action", json_string(change.action)),
            ("what", json_string(change.what)),
            ("name", json_string(change.name)),
            ("detail", json_string(change.detail)),
        ]))
    return json_list(elements) + "\n"
