"""Reports of changes as lines of text or JSON."""

import json

_SIGNS = {"add": "+", "drop": "-", "rename": "~", "alter": "*"}
_BEFORE_DETAIL = {"rename": " -> ", "alter": ": "}


def text_lines(changes):
    return [_text_line(change) for change in changes] or ["no changes"]


def _text_line(change):
    line = f"{_SIGNS[change.action]} {change.what} {change.name}"
    if change.detail:
        line += _BEFORE_DETAIL[change.action] + change.detail
    return line


def json_lines(changes):
    objects = [
        {"action": change.action, "what": change.what, "name": change.name, "detail": change.detail}
        for change in changes
    ]
    return json.dumps(objects, indent=2, ensure_ascii=False).split("\n")


REPORTS = {"text": text_lines, "json": json_lines}
