"""Turning text into values; everything raises ValueError if it is wrong."""

import re
from datetime import date

DEFAULT_STEPS = ["active"]
NAME = re.compile(r"[a-z][a-z0-9-]*")
NUMBER = re.compile(r"[1-9][0-9]{0,3}")
TIME = re.compile(r"(?:([1-9][0-9]{0,3})h)?(?:([1-9]|[1-5][0-9])m)?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def text(raw):
    """Any text; white space is tidied and something must remain."""
    tidy = " ".join(raw.split())
    if not tidy:
        raise ValueError(raw)
    return tidy


def name(raw):
    if not NAME.fullmatch(raw) or raw == "none":
        raise ValueError(raw)
    return raw


def number(raw):
    if not NUMBER.fullmatch(raw):
        raise ValueError(raw)
    return int(raw)


def priority(raw):
    if raw not in ("1", "2", "3", "4", "5"):
        raise ValueError(raw)
    return int(raw)


def day(raw):
    """A date stays text, because that sorts correctly."""
    if not DATE.fullmatch(raw):
        raise ValueError(raw)
    date.fromisoformat(raw)
    return raw


def optional_name(raw):
    return name(raw) if raw else ""


def minutes(raw):
    """Read a time such as `2h30m` as minutes."""
    match = TIME.fullmatch(raw)
    if not match or not raw:
        raise ValueError(raw)
    return 60 * int(match[1] or 0) + int(match[2] or 0)


def show_time(total):
    hours, rest = divmod(total, 60)
    return (f"{hours}h" if hours else "") + (f"{rest}m" if rest or not hours else "")


def optional_day(raw):
    return day(raw) if raw else ""


def _list(raw, read):
    return [read(part.strip()) for part in raw.split(",")] if raw.strip() else []


def names(raw):
    """A list of names in the order given, none of them twice."""
    found = _list(raw, name)
    if len(set(found)) != len(found):
        raise ValueError(raw)
    return found


def steps(raw):
    """The steps between open and done, at least one."""
    found = names(raw)
    if not found or set(found) & {"open", "done", "dropped"}:
        raise ValueError(raw)
    return found


def labels(raw):
    return sorted(set(_list(raw, name)))


def numbers(raw):
    return sorted(set(_list(raw, number)))


def ranges(raw):
    """IDs and ranges such as `3,7-9`; at least one."""
    found = set()
    for part in raw.split(","):
        first, dash, last = part.strip().partition("-")
        first = number(first)
        last = number(last) if dash else first
        if last < first:
            raise ValueError(part)
        found.update(range(first, last + 1))
    return sorted(found)


def some(read):
    """Like the list reader given, but the list must not be empty."""
    def reader(raw):
        found = read(raw)
        if not found:
            raise ValueError(raw)
        return found
    return reader


def show(value):
    """The text of a field's value as in the files."""
    if isinstance(value, list):
        return ", ".join(str(part) for part in value)
    return str(value)


def show_or_none(value):
    return show(value) or "none"


# The fields of an issue in the order of its file, and how each is read.
FIELDS = {
    "title": text,
    "status": name,
    "priority": priority,
    "owner": optional_name,
    "due": optional_day,
    "labels": labels,
    "needs": numbers,
}

# What `FIELD+=VALUE` and `FIELD-=VALUE` read, for the fields that have them.
STEPS = {
    "priority": priority,
    "due": number,
    "labels": some(labels),
    "needs": some(numbers),
}
LEFT_OUT = ("due",)      # their lines are not written when they are empty
