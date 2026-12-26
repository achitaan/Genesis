"""The forms of values. The parse functions raise ValueError."""

import re
from datetime import date

STATUSES = ("open", "active", "done", "dropped")
CLOSED = ("done", "dropped")
PRIORITIES = (1, 2, 3, 4, 5)
NOBODY = ""
NONE = "none"  # stands for an empty value in events and reports

WHITE_SPACE = " \t\n\r\f\v"
WORD = re.compile(r"[a-z][a-z0-9-]*")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
NUMBER = re.compile(r"[1-9][0-9]{0,3}")


def parse_text(text):
    """Makes runs of white space one space; something must remain."""
    text = re.sub(f"[{WHITE_SPACE}]+", " ", text).strip(" ")
    if not text:
        raise ValueError("an empty text")
    return text


def parse_word(text):
    """Returns the name of a person or a label."""
    if not WORD.fullmatch(text) or text == NONE:
        raise ValueError(f"not a person or label: {text!r}")
    return text


def parse_date(text):
    if not DATE.fullmatch(text):
        raise ValueError(f"not a date: {text!r}")
    date.fromisoformat(text)
    return text


def parse_number(text):
    """Returns a number from 1 to 9999, such as the ID of an issue."""
    if not NUMBER.fullmatch(text):
        raise ValueError(f"not a number from 1 to 9999: {text!r}")
    return int(text)


def parse_priority(text):
    number = parse_number(text)
    if number not in PRIORITIES:
        raise ValueError(f"not a priority: {text!r}")
    return number


def parse_status(text):
    if text not in STATUSES:
        raise ValueError(f"not a status: {text!r}")
    return text


def parse_owner(text):
    return parse_word(text) if text else NOBODY


def split_list(text):
    """Splits at commas; an empty text is an empty list."""
    if not text.strip(WHITE_SPACE):
        return []
    return [part.strip(WHITE_SPACE) for part in text.split(",")]


def parse_unique_words(text):
    """Returns people or labels in the order given; none may be repeated."""
    words = [parse_word(part) for part in split_list(text)]
    if len(set(words)) < len(words):
        raise ValueError(f"something stands twice: {text!r}")
    return words


def parse_labels(text):
    return sorted({parse_word(part) for part in split_list(text)})


def parse_needs(text):
    return sorted({parse_number(part) for part in split_list(text)})


def join_list(values):
    return ", ".join(map(str, values))
