"""Shows changes as text or json."""

import json

SIGNS = {"add": "+", "drop": "-", "rename": "~", "alter": "*"}
SEPARATORS = {"rename": " -> ", "alter": ": "}


def text_lines(changes):
    return [_text_line(change) for change in changes] or ["no changes"]


def _text_line(change):
    line = f"{SIGNS[change.action]} {change.what} {change.name}"
    return line + SEPARATORS.get(change.action, "") + change.detail


def json_lines(changes):
    data = [
        {
            "action": change.action,
            "what": change.what,
            "name": change.name,
            "detail": change.detail,
        }
        for change in changes
    ]
    return json.dumps(data, indent=2, ensure_ascii=False).split("\n")
