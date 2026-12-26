"""Forms of words shared by site.txt and the commands, and how values are printed.

Every parse function returns the value or raises ValueError. Dates are day
numbers (date.toordinal), money is whole cents.
"""

import re
from datetime import date


def _match(pattern, word):
    match = re.fullmatch(pattern, word)
    if not match:
        raise ValueError(word)
    return match


def split_words(line):
    """The words of a line, separated by blanks (spaces or tabs)."""
    return [word for word in re.split(r"[ \t]+", line) if word]


def parse_name(word):
    return _match(r"[a-z][a-z0-9-]*", word)[0]


def parse_integer(word):
    return int(_match(r"[1-9][0-9]*", word)[0])


def parse_pitch(word):
    """A pitch such as T12, as (letter, number)."""
    match = _match(r"([A-Z])([1-9][0-9]*)", word)
    return match[1], int(match[2])


def parse_percent(word):
    value = int(_match(r"(0|[1-9][0-9]*)%", word)[1])
    if value > 100:
        raise ValueError(word)
    return value


def parse_amount(word):
    match = _match(r"([0-9]+)(?:\.([0-9]{2}))?", word)
    return int(match[1]) * 100 + int(match[2] or 0)


def parse_date(word):
    match = _match(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", word)
    return date(int(match[1]), int(match[2]), int(match[3])).toordinal()


def format_date(day):
    return date.fromordinal(day).isoformat()


def format_money(cents):
    sign = "-" if cents < 0 else ""
    return "%s%d.%02d" % (sign, abs(cents) // 100, abs(cents) % 100)


def percent_of(cents, percent):
    """A percentage of a sum that is not negative, rounded half a cent up."""
    return (cents * percent + 50) // 100
