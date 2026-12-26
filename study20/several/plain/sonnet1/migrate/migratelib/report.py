"""Changes as text or json."""
import json

_SIGNS = {"add": "+", "drop": "-", "rename": "~", "alter": "*"}


def _line(change):
    line = "%s %s %s" % (_SIGNS[change.action], change.what, change.name)
    if change.action == "rename":
        line += " -> " + change.detail
    elif change.action == "alter":
        line += ": " + change.detail
    return line


def as_text(changes):
    if not changes:
        return "no changes\n"
    return "".join(_line(c) + "\n" for c in changes)


def as_json(changes):
    return json.dumps(
        [{"action": c.action, "what": c.what, "name": c.name,
          "detail": c.detail} for c in changes], indent=2) + "\n"
