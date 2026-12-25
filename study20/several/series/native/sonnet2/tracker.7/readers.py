"""Reads the single values of a command line."""
from model.dates import is_date
from model.own_fields import OwnField, is_field_name, is_kind, make_field
from model.times import time_minutes
from model.values import (is_id, is_name, is_priority, is_step_list, normalize_text,
                          split_list, unique_ids)
from query.order import KEYS, SortKey


class UsageError(Exception):
    """The command line is wrong."""


def read_text(value: str) -> str:
    text = normalize_text(value)
    if text == "":
        raise UsageError("empty text")
    return text


def read_person(value: str) -> str:
    if not is_name(value):
        raise UsageError("bad name " + value)
    return value


def read_names(value: str) -> list[str]:
    return [read_person(part) for part in split_list(value)]


def read_id(value: str) -> int:
    if not is_id(value):
        raise UsageError("bad number " + value)
    return int(value)


def read_priority(value: str) -> int:
    if not is_priority(value):
        raise UsageError("bad priority " + value)
    return int(value)


def read_date(value: str) -> str:
    if not is_date(value):
        raise UsageError("bad date")
    return value


def read_sort(value: str) -> list[SortKey]:
    keys: list[SortKey] = []
    for part in split_list(value):
        descending = part.endswith(":desc")
        name = part[:-5] if descending else part
        if name not in KEYS and not is_field_name(name):
            raise UsageError("unknown sort key")
        keys.append(SortKey(name, descending))
    return keys


def read_ids(value: str) -> list[int]:
    """The IDS of `set` and `say`: numbers and ranges `A-B`."""
    numbers: list[int] = []
    for part in split_list(value):
        dash = part.find("-")
        if dash < 0:
            numbers.append(read_id(part))
            continue
        first = read_id(part[:dash])
        last = read_id(part[dash + 1:])
        if first > last:
            raise UsageError("bad range " + part)
        for number in range(first, last + 1):
            numbers.append(number)
    if len(numbers) == 0:
        raise UsageError("no number")
    return unique_ids(numbers)


def read_field(name: str, kind: str) -> OwnField:
    """The NAME and KIND of `field`."""
    if not is_field_name(name):
        raise UsageError("bad field name " + name)
    parts = split_list(kind)
    if not is_kind(parts):
        raise UsageError("unknown kind " + kind)
    return make_field(name, parts)


def read_time(value: str) -> str:
    if time_minutes(value) < 0:
        raise UsageError("bad time " + value)
    return value


def read_steps(value: str) -> list[str]:
    steps = split_list(value)
    if not is_step_list(steps):
        raise UsageError("bad steps")
    return steps
