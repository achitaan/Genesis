"""The forms of values, as given on the command line and kept in files."""
import datetime
import re

STATUSES = ("open", "active", "done", "dropped")
CLOSED = ("done", "dropped")

_WORD = re.compile(r"[a-z][a-z0-9\-]*")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ID = re.compile(r"[1-9][0-9]{0,3}")


class Invalid(ValueError):
    pass


def collapse(text):
    return " ".join(text.split())


def text(value):
    value = collapse(value)
    if not value:
        raise Invalid("empty text")
    return value


def word(value):
    """A person or a label."""
    if not _WORD.fullmatch(value) or value == "none":
        raise Invalid("not a person or label: " + value)
    return value


def date(value):
    if not _DATE.fullmatch(value):
        raise Invalid("not a date: " + value)
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        raise Invalid("not a date: " + value)
    return value


def number(value):
    """A number from 1 to 9999: an ID."""
    if not _ID.fullmatch(value):
        raise Invalid("not a number: " + value)
    return int(value)


def priority(value):
    if value not in ("1", "2", "3", "4", "5"):
        raise Invalid("not a priority: " + value)
    return int(value)


def status(value):
    if value not in STATUSES:
        raise Invalid("not a status: " + value)
    return value


def parts(value):
    """The parts of a comma separated list, in the order written."""
    if not value.strip():
        return []
    return [part.strip() for part in value.split(",")]


def labels(value):
    return sorted({word(part) for part in parts(value)})


def numbers(value):
    return sorted({number(part) for part in parts(value)})


def distinct_words(value):
    """A list of init: kept in order, nothing named twice."""
    result = [word(part) for part in parts(value)]
    if len(set(result)) != len(result):
        raise Invalid("named twice: " + value)
    return result


def people(value):
    result = distinct_words(value)
    if not result:
        raise Invalid("no people")
    return result
