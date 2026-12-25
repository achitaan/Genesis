"""The text and JSON forms of a list of changes."""

import json

from changes.kinds import Change

SIGNS = {"add": "+", "drop": "-", "rename": "~", "alter": "*"}


def _change_line(change: Change) -> str:
    line = f"{SIGNS[change.action]} {change.what} {change.name}"
    if change.action == "rename":
        return f"{line} -> {change.detail}"
    if change.action == "alter" or change.what == "key":
        return f"{line}: {change.detail}"
    return line


def changes_as_text(changes: list[Change]) -> list[str]:
    if not changes:
        return ["no changes"]
    return [_change_line(change) for change in changes]


def changes_as_json(changes: list[Change]) -> list[str]:
    items: list[dict[str, str]] = []
    for change in changes:
        items.append(
            {
                "action": change.action,
                "what": change.what,
                "name": change.name,
                "detail": change.detail,
            }
        )
    return [json.dumps(items, indent=2, ensure_ascii=False)]
