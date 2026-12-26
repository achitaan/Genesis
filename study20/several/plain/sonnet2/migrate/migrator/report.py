"""Changes as text and as json."""
import json

_SIGNS = {"add": "+", "drop": "-", "rename": "~", "alter": "*"}


def _line(change):
    line = f"{_SIGNS[change.action]} {change.what} {change.name}"
    if change.action == "rename":
        line += f" -> {change.detail}"
    elif change.action == "alter":
        line += f": {change.detail}"
    return line


def as_text(changes):
    if not changes:
        return "no changes\n"
    return "".join(_line(change) + "\n" for change in changes)


def as_json(changes):
    records = [{"action": c.action, "what": c.what, "name": c.name, "detail": c.detail}
               for c in changes]
    return json.dumps(records, indent=2) + "\n"
