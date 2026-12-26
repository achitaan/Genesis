"""The kinds of values: how they are recognised and written.

The parse_ functions take text as typed and return the value, or raise
ValueError.
"""
import datetime
import re

STATUSES = ("open", "active", "done", "dropped")
CLOSED = ("done", "dropped")
PRIORITIES = ("1", "2", "3", "4", "5")

_NAME = re.compile(r"[a-z][a-z0-9-]*")
_ID = re.compile(r"[1-9][0-9]{0,3}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def parse_text(text):
    """NAME, TITLE and TEXT: white space collapsed, not empty."""
    text = " ".join(text.split())
    if not text:
        raise ValueError("empty text")
    return text


def parse_name(text):
    """A person or a label."""
    if not _NAME.fullmatch(text) or text == "none":
        raise ValueError(f"bad name {text!r}")
    return text


def parse_date(text):
    if not _DATE.fullmatch(text):
        raise ValueError(f"bad date {text!r}")
    datetime.date.fromisoformat(text)
    return text


def parse_priority(text):
    if text not in PRIORITIES:
        raise ValueError(f"bad priority {text!r}")
    return int(text)


def parse_id(text):
    if not _ID.fullmatch(text):
        raise ValueError(f"bad number {text!r}")
    return int(text)


def parse_status(text):
    if text not in STATUSES:
        raise ValueError(f"bad status {text!r}")
    return text


def split_list(text):
    """The parts of a comma separated list, in the order written."""
    if not text.strip():
        return []
    return [part.strip() for part in text.split(",")]


def parse_owner(text):
    """A person, or "" for nobody."""
    return parse_name(text) if text else ""


def parse_labels(text):
    return sorted({parse_name(part) for part in split_list(text)})


def parse_ids(text):
    return sorted({parse_id(part) for part in split_list(text)})


def join(items):
    return ", ".join(str(item) for item in items)
