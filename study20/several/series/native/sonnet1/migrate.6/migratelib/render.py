"""Changes as text and JSON, and schemas in standard form."""
import json

SIGNS = {"add": "+", "drop": "-", "rename": "~", "alter": "*"}


def text_line(change):
    line = SIGNS[change.action] + " " + change.what + " " + change.name
    if change.what == "key":
        return line + ": " + change.detail
    if change.action == "rename":
        line += " -> " + change.detail
    elif change.action == "alter":
        line += ": " + change.detail
    return line


def text_lines(changes):
    if len(changes) == 0:
        return ["no changes"]
    return [text_line(change) for change in changes]


def json_lines(changes):
    entries = []
    for change in changes:
        entries.append({"action": change.action, "what": change.what,
                        "name": change.name, "detail": change.detail})
    return [json.dumps(entries, indent=2)]


def risk_lines(risks):
    """The risks and, at the end, their number."""
    if len(risks) == 0:
        return ["no risks"]
    lines = [risk.level + " " + risk.name + ": " + risk.text for risk in risks]
    lines.append(str(len(risks)) + " risks")
    return lines


def risk_json_lines(risks):
    entries = [{"level": risk.level, "name": risk.name, "text": risk.text} for risk in risks]
    return [json.dumps(entries, indent=2)]


def column_line(column):
    words = [column.name, column.ctype.text()]
    if column.key:
        words.append("key")
    if column.null:
        words.append("null")
    if column.default is not None:
        words.append("default " + column.default)
    if column.ref is not None:
        words.append("-> " + column.ref.text())
    if column.note != "":
        words.append("note " + column.note)
    return "  " + " ".join(words)


def schema_lines(schema):
    lines = []
    for table in schema.tables:
        if len(lines) > 0:
            lines.append("")
        note = "" if table.note == "" else " note " + table.note
        lines.append("table " + table.name + note)
        lines.extend([column_line(column) for column in table.columns])
        for key_line in table.key_lines:
            lines.append("  key " + ", ".join(key_line.columns))
        for index in table.indexes:
            kind = "unique" if index.unique else "index"
            lines.append("  " + kind + " " + ", ".join(index.columns))
    return lines
