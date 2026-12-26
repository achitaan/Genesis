"""Shows changes as text and as JSON."""

from changes.change import Change
from output.jsontext import json_list, json_object, json_string

SIGNS: dict[str, str] = {"add": "+", "drop": "-", "rename": "~", "alter": "*"}


def changes_as_text(changes: list[Change]) -> str:
    if not changes:
        return "no changes\n"
    return "".join([format_change(change) + "\n" for change in changes])


def format_change(change: Change) -> str:
    line = f"{SIGNS[change.action]} {change.what} {change.name}"
    if change.action == "rename":
        return line + " -> " + change.detail
    if change.action == "alter" or change.what == "key":
        return line + ": " + change.detail
    return line


def changes_as_json(changes: list[Change]) -> str:
    elements: list[str] = []
    for change in changes:
        elements.append(json_object([
            ("action", json_string(change.action)),
            ("what", json_string(change.what)),
            ("name", json_string(change.name)),
            ("detail", json_string(change.detail)),
        ]))
    return json_list(elements) + "\n"
