"""The forms of words that site.txt and the commands have in common."""

import re
from datetime import date

NAME = re.compile(r"[a-z][a-z0-9-]*")
PITCH = re.compile(r"[A-Z][1-9][0-9]*")
INTEGER = re.compile(r"[1-9][0-9]*")
AMOUNT = re.compile(r"([0-9]+)(?:\.([0-9]{2}))?")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class WordError(Exception):
    """A word does not have the form that is needed."""


def _matching(pattern, word):
    match = pattern.fullmatch(word)
    if not match:
        raise WordError(word)
    return match


def parse_name(word):
    return _matching(NAME, word)[0]


def parse_pitch(word):
    return _matching(PITCH, word)[0]


def parse_integer(word):
    return int(_matching(INTEGER, word)[0])


def parse_percent(word):
    if word == "0%":
        return 0
    value = parse_integer(word[:-1])
    if word[-1] != "%" or value > 100:
        raise WordError(word)
    return value


def parse_amount(word):
    """Return an amount of money in cents."""
    match = _matching(AMOUNT, word)
    return int(match[1]) * 100 + int(match[2] or 0)


def parse_date(word):
    _matching(DATE, word)
    try:
        return date.fromisoformat(word)
    except ValueError:
        raise WordError(word) from None


def format_money(cents):
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02}"


def part_of(cents, percent):
    """Return a percentage of an amount, rounded half up."""
    return (cents * percent + 50) // 100
