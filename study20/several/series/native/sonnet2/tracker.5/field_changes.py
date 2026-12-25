"""Reads the FIELD=VALUE, FIELD+=VALUE and FIELD-=VALUE words of `set`."""
from model.own_fields import is_field_name
from model.values import STATUSES, split_list, unique_ids, unique_names
from readers import (UsageError, read_date, read_id, read_names, read_person,
                     read_priority, read_text)

SHIFTABLE = ["labels", "needs", "priority", "due"]
SET_FIELDS = ["title", "priority", "owner", "labels", "status", "due", "needs"]


class Change:
    """One change of `set`, already checked; operator is =, += or -=."""

    def __init__(self, field: str, operator: str, text: str,
                 names: list[str], ids: list[int]):
        self.field = field
        self.operator = operator
        self.text = text
        self.names = names
        self.ids = ids


def read_change(word: str) -> Change:
    equals = word.find("=")
    if equals < 0:
        raise UsageError("FIELD=VALUE expected")
    field = word[:equals]
    operator = "="
    if field.endswith("+") or field.endswith("-"):
        operator = field[-1] + "="
        field = field[:-1]
        if field not in SHIFTABLE:
            raise UsageError(operator + " does not fit " + field)
    value = word[equals + 1:].strip()
    change = Change(field, operator, value, [], [])
    if field == "title":
        change.text = read_text(value)
    elif field == "priority":
        read_priority(value)
    elif field == "owner":
        if value != "":
            read_person(value)
    elif field == "labels":
        change.names = unique_names(read_names(value))
        if operator != "=" and len(change.names) == 0:
            raise UsageError("empty list")
    elif field == "status":
        if value not in STATUSES:
            raise UsageError("unknown status")
    elif field == "due":
        if operator != "=":
            read_id(value)
        elif value != "":
            read_date(value)
    elif field == "needs":
        change.ids = unique_ids([read_id(part) for part in split_list(value)])
        if operator != "=" and len(change.ids) == 0:
            raise UsageError("empty list")
    elif not is_field_name(field):
        raise UsageError("unknown field " + field)
    return change


def read_own_value(word: str) -> Change:
    """One NAME=VALUE of `new`."""
    equals = word.find("=")
    name = word[:equals]
    if equals < 0 or not is_field_name(name):
        raise UsageError("NAME=VALUE expected")
    return Change(name, "=", word[equals + 1:].strip(), [], [])
