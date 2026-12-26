"""Turning text into values; everything raises ValueError if it is wrong."""

import re
from datetime import date

STATUSES = ["open", "active", "done", "dropped"]
NAME = re.compile(r"[a-z][a-z0-9-]*")
NUMBER = re.compile(r"[1-9][0-9]{0,3}")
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


def status(raw):
    if raw not in STATUSES:
        raise ValueError(raw)
    return raw


def day(raw):
    """A date stays text, because that sorts correctly."""
    if not DATE.fullmatch(raw):
        raise ValueError(raw)
    date.fromisoformat(raw)
    return raw


def optional_name(raw):
    return name(raw) if raw else ""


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


def labels(raw):
    return sorted(set(_list(raw, name)))


def numbers(raw):
    return sorted(set(_list(raw, number)))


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
    "status": status,
    "priority": priority,
    "owner": optional_name,
    "due": optional_day,
    "labels": labels,
    "needs": numbers,
}
LEFT_OUT = ("due",)      # their lines are not written when they are empty
