"""The forms of the values in arguments, files and queries.

Every `parse_...` function returns the value or raises ValueError.
"""

import re
from datetime import date

from textio import WHITE_SPACE, single_spaced

OPEN, ACTIVE, DONE, DROPPED = STATUSES = ("open", "active", "done", "dropped")
PRIORITIES = range(1, 6)
NOBODY = ""
NONE = "none"  # how something empty is shown; so it cannot be a name

_NAME = re.compile("[a-z][a-z0-9-]*")
_NUMBER = re.compile("[1-9][0-9]{0,3}")
_DATE = re.compile("[0-9]{4}-[0-9]{2}-[0-9]{2}")


def parse_text(text):
    """A name, title or remark."""
    text = single_spaced(text)
    if not text:
        raise ValueError("a text is empty")
    return text


def parse_name(text):
    """A person or a label."""
    if not _NAME.fullmatch(text) or text == NONE:
        raise ValueError(f"{text!r} is not a name")
    return text


def parse_owner(text):
    return parse_name(text) if text else NOBODY


def parse_date(text):
    if not _DATE.fullmatch(text):
        raise ValueError(f"{text!r} is not a date")
    date.fromisoformat(text)
    return text


def parse_number(text):
    """A number from 1 to 9999, such as an ID."""
    if not _NUMBER.fullmatch(text):
        raise ValueError(f"{text!r} is not a number from 1 to 9999")
    return int(text)


def parse_priority(text):
    number = parse_number(text)
    if number not in PRIORITIES:
        raise ValueError(f"{text!r} is not a priority")
    return number


def parse_status(text):
    if text not in STATUSES:
        raise ValueError(f"{text!r} is not a status")
    return text


def split_list(text):
    """The parts of a list separated by commas."""
    text = text.strip(WHITE_SPACE)
    return [part.strip(WHITE_SPACE) for part in text.split(",")] if text else []


def parse_name_set(text):
    """Names, sorted and without repetitions."""
    return sorted({parse_name(part) for part in split_list(text)})


def parse_number_set(text):
    """Numbers, sorted and without repetitions."""
    return sorted({parse_number(part) for part in split_list(text)})


def parse_distinct_names(text):
    """Names in the order given; none may be repeated."""
    names = [parse_name(part) for part in split_list(text)]
    if len(set(names)) < len(names):
        raise ValueError("a name is given twice")
    return names


def parse_people(text):
    """The people of a project, at least one."""
    people = parse_distinct_names(text)
    if not people:
        raise ValueError("there are no people")
    return people


def show_list(items):
    return ", ".join(map(str, items))


def show_ids(ids):
    return ", ".join(f"#{number}" for number in ids)
