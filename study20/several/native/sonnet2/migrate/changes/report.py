"""The text and json forms of a list of changes."""
from changes.change import Change, change_line


def text_report(changes: list[Change]) -> str:
    if len(changes) == 0:
        return "no changes\n"
    return "".join([change_line(change) + "\n" for change in changes])


def string(text: str) -> str:
    result = '"'
    for char in text:
        if char == '"' or char == "\\":
            result += "\\" + char
        elif char == "\n":
            result += "\\n"
        elif char == "\r":
            result += "\\r"
        elif char == "\t":
            result += "\\t"
        elif char == "\b":
            result += "\\b"
        elif char == "\f":
            result += "\\f"
        elif ord(char) < 32:
            code = ord(char)
            result += "\\u00" + "0123456789abcdef"[code // 16] + "0123456789abcdef"[code % 16]
        else:
            result += char
    return result + '"'


def json_report(changes: list[Change]) -> str:
    if len(changes) == 0:
        return "[]\n"
    elements: list[str] = []
    for change in changes:
        members = [
            '    "action": ' + string(change.action),
            '    "what": ' + string(change.what),
            '    "name": ' + string(change.name),
            '    "detail": ' + string(change.detail),
        ]
        elements.append("  {\n" + ",\n".join(members) + "\n  }")
    return "[\n" + ",\n".join(elements) + "\n]\n"
