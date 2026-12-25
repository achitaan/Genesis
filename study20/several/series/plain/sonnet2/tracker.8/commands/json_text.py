"""Writes the JSON form of issues."""
from model.custom import FieldDef
from model.issue import Event, Issue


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


def block(opening: str, closing: str, items: list[str], indent: str) -> str:
    """A list or object; the items are already written one level deeper."""
    if len(items) == 0:
        return opening + closing
    inner = indent + "  "
    body = ",\n".join([inner + item for item in items])
    return opening + "\n" + body + "\n" + indent + closing


def own_member(issue: Issue, definition: FieldDef) -> str:
    value = issue.values.get(definition.name, "")
    if definition.kind != "number" or value == "":
        value = string(value)
    return string(definition.name) + ": " + value


def issue_object(issue: Issue, fields: list[FieldDef], with_events: bool,
                 indent: str) -> str:
    inner = indent + "  "
    deeper = inner + "  "
    members = [
        '"id": ' + str(issue.number),
        '"title": ' + string(issue.title),
        '"status": ' + string(issue.status),
        '"priority": ' + str(issue.priority),
        '"owner": ' + string(issue.owner),
        '"due": ' + string(issue.due),
        '"labels": ' + block("[", "]", [string(label) for label in issue.labels], inner),
        '"needs": ' + block("[", "]", [str(number) for number in issue.needs], inner),
        '"created": ' + string(issue.created()),
        '"updated": ' + string(issue.updated()),
        '"minutes": ' + str(issue.minutes()),
    ]
    members += [own_member(issue, definition) for definition in fields]
    if with_events:
        events: list[str] = []
        for event in issue.events:
            parts = ['"day": ' + string(event.day),
                     '"person": ' + string(event.person),
                     '"text": ' + string(event.text)]
            events.append(block("{", "}", parts, deeper))
        members.append('"events": ' + block("[", "]", events, inner))
    return block("{", "}", members, indent)


def issue_list(issues: list[Issue], fields: list[FieldDef]) -> str:
    objects = [issue_object(issue, fields, False, "  ") for issue in issues]
    return block("[", "]", objects, "")


def event_list(entries: list[tuple[Issue, Event]]) -> str:
    """The events of `history`, each with its issue."""
    objects: list[str] = []
    for issue, event in entries:
        parts = ['"day": ' + string(event.day),
                 '"issue": ' + str(issue.number),
                 '"title": ' + string(issue.title),
                 '"person": ' + string(event.person),
                 '"text": ' + string(event.text)]
        objects.append(block("{", "}", parts, "  "))
    return block("[", "]", objects, "")
