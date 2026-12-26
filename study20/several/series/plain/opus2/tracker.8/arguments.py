"""Reads single values of the command line; wrong ones are a UsageError."""

from errors import UsageError
from project.ownfields import Kind, is_field_name, parse_kind
from project.rules import ADD, REPLACE, TAKE_AWAY, Edit
from project.statuses import parse_steps
from project.values import (
    PRIORITIES,

    is_date,
    is_id,
    is_word,
    normalize,
    parse_ids,
    parse_words,
    split_list,
)
from project.worktime import parse_time


def required_person(text: str) -> str:
    if not is_word(text):
        raise UsageError("not a person: " + text)
    return text


def required_date(text: str) -> str:
    if not is_date(text):
        raise UsageError("not a date: " + text)
    return text


def required_words(text: str) -> list[str]:
    words = parse_words(text)
    if words is None:
        raise UsageError("not a list of names: " + text)
    return words


def required_time(text: str) -> int:
    minutes = parse_time(text)
    if minutes is None:
        raise UsageError("not a time: " + text)
    return minutes


def required_field_name(text: str) -> str:
    if not is_field_name(text):
        raise UsageError("not a name for a field: " + text)
    return text


def required_kind(text: str) -> Kind:
    kind = parse_kind(text)
    if kind is None:
        raise UsageError("not a kind of field: " + text)
    return kind


def required_steps(text: str) -> list[str]:
    steps = parse_steps(text)
    if steps is None:
        raise UsageError("not a list of steps: " + text)
    return steps


def required_id(text: str) -> int:
    if not is_id(text):
        raise UsageError("not an ID: " + text)
    return int(text)


def parse_id_ranges(text: str) -> list[int]:
    """The sorted numbers of a list like `3,7-9`, each once."""
    numbers: set[int] = set()
    for part in split_list(text):
        ends = [required_id(end) for end in part.split("-")]
        if len(ends) > 2 or ends[0] > ends[-1]:
            raise UsageError("not a range of IDs: " + part)
        numbers.update(range(ends[0], ends[-1] + 1))
    if not numbers:
        raise UsageError("no ID is given")
    return sorted(numbers)


def required_text(text: str) -> str:
    result = normalize(text)
    if result == "":
        raise UsageError("a text is empty")
    return result


def parse_edit(argument: str) -> Edit:
    """Reads FIELD=VALUE, FIELD+=VALUE or FIELD-=VALUE."""
    sign = argument.find("=")
    if sign < 0:
        raise UsageError("not of the form FIELD=VALUE: " + argument)
    field = argument[:sign]
    value = argument[sign + 1:].strip()
    if field.endswith("+"):
        return parse_relative_edit(field[:-1], ADD, value)
    if field.endswith("-"):
        return parse_relative_edit(field[:-1], TAKE_AWAY, value)
    return Edit(field, REPLACE, parse_new_value(field, value))


def parse_own_field_edit(argument: str) -> Edit:
    """Reads a NAME=VALUE for a field that only the project can define."""
    edit = parse_edit(argument)
    if not is_field_name(edit.field):
        raise UsageError("not the name of an own field: " + edit.field)
    return edit


def parse_relative_edit(field: str, operation: str, value: str) -> Edit:
    if field == "labels" or field == "needs":
        if value == "":
            raise UsageError("an empty list for " + field)
        return Edit(field, operation, parse_new_value(field, value))
    allowed = False
    if field == "priority":
        allowed = value in PRIORITIES
    elif field == "due":
        allowed = is_id(value)  # numbers of days have the same form
    if not allowed:
        raise UsageError(f"{field} cannot be changed by {value}")
    return Edit(field, operation, value)


def parse_new_value(field: str, value: str) -> str:
    """The value for a field in the form that Edit wants."""
    if is_field_name(field):
        return value
    if field == "title":
        return required_text(value)
    if field == "labels":
        return ", ".join(sorted(set(required_words(value))))
    if field == "needs":
        ids = parse_ids(value)
        if ids is None:
            raise UsageError("not a list of IDs: " + value)
        return ", ".join([str(number) for number in ids])
    allowed = False
    if field == "status":
        allowed = is_word(value)  # only the project tells which there are
    elif field == "priority":
        allowed = value in PRIORITIES
    elif field == "owner":
        allowed = value == "" or is_word(value)
    elif field == "due":
        allowed = value == "" or is_date(value)
    if not allowed:
        raise UsageError(f"not a field with a right value: {field}={value}")
    return value
