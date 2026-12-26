"""Reads single arguments and values; a wrong form raises UsageError."""

from errors import UsageError
from project.dates import is_date
from project.edits import ADD, SET, TAKE, Edit
from project.files import parse_steps
from project.ownfields import OwnField, is_own_name, parse_own_field
from project.values import (
    PRIORITIES,

    is_id,
    is_word,
    normalize,
    parse_ids,
    parse_number_ranges,
    parse_words,
)
from project.worktime import parse_time

ADJUSTABLE_FIELDS = ["labels", "needs", "priority", "due"]


def required_text(text: str) -> str:
    result = normalize(text)
    if result == "":
        raise UsageError("a text is empty")
    return result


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


def required_own_field(name: str, kind: str) -> OwnField:
    field = parse_own_field(name, kind)
    if field is None:
        raise UsageError(f"not a possible field: {name} {kind}")
    return field


def required_steps(text: str) -> list[str]:
    steps = parse_steps(text)
    if steps is None:
        raise UsageError("not a list of steps: " + text)
    return steps


def required_number(text: str) -> int:
    """An ID or another number from 1 to 9999."""
    if not is_id(text):
        raise UsageError("not a number from 1 to 9999: " + text)
    return int(text)


def required_numbers(text: str) -> list[int]:
    numbers = parse_number_ranges(text)
    if numbers is None:
        raise UsageError("not a list of IDs: " + text)
    return numbers


def required_time(text: str) -> int:
    minutes = parse_time(text)
    if minutes == 0:
        raise UsageError("not a time: " + text)
    return minutes


def parse_edit(argument: str) -> Edit:
    sign = argument.find("=")
    if sign < 0:
        raise UsageError("not of the form FIELD=VALUE: " + argument)
    field = argument[:sign]
    value = argument[sign + 1:].strip()
    operator = SET
    if field.endswith("+"):
        operator = ADD
    elif field.endswith("-"):
        operator = TAKE
    if operator != SET:
        field = field[:-1]
        if field not in ADJUSTABLE_FIELDS or value == "":
            raise UsageError("not a possible change: " + argument)
    return Edit(field, operator, edit_value(field, operator, value))


def parse_own_edit(argument: str) -> Edit:
    """A NAME=VALUE for a field that a project defines."""
    sign = argument.find("=")
    if sign < 0 or not is_own_name(argument[:sign]):
        raise UsageError("not a value for an own field: " + argument)
    return Edit(argument[:sign], SET, argument[sign + 1:].strip())


def edit_value(field: str, operator: str, value: str) -> str:
    """The value as an Edit has it."""
    if field == "title":
        return required_text(value)
    if field == "labels":
        return ", ".join(sorted(set(required_words(value))))
    if field == "needs":
        ids = parse_ids(value)
        if ids is None:
            raise UsageError("not a list of IDs: " + value)
        return ", ".join([str(number) for number in ids])
    allowed = is_own_name(field)
    if field == "status":
        allowed = is_word(value)
    elif field == "priority":
        allowed = value in PRIORITIES
    elif field == "owner":
        allowed = value == "" or is_word(value)
    elif field == "due" and operator == SET:
        allowed = value == "" or is_date(value)
    elif field == "due":
        allowed = is_id(value)
    if not allowed:
        raise UsageError(f"not a right value for {field}: {value}")
    return value
