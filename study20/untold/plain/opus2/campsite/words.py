"""The kinds of words used in commands and files: how they are read and printed.

Money is held in whole cents, days as ordinal numbers (date.toordinal), so that nights can be counted.
All parse functions raise ValueError if the word does not have its form.
"""
import re
from datetime import date

NAME = r"[a-z][a-z0-9-]*"
INTEGER = r"[1-9][0-9]*"
PITCH = rf"[A-Z]{INTEGER}"


def split_words(line):
    return [word for word in re.split(r"[ \t]+", line) if word]


def _match(pattern, word):
    match = re.fullmatch(pattern, word)
    if not match:
        raise ValueError(word)
    return match


def is_name(word):
    return re.fullmatch(NAME, word) is not None


def is_pitch(word):
    return re.fullmatch(PITCH, word) is not None


def parse_name(word):
    return _match(NAME, word)[0]


def parse_integer(word):
    return int(_match(INTEGER, word)[0])


def parse_percent(word):
    percent = int(_match(rf"(0|{INTEGER})%", word)[1])
    if percent > 100:
        raise ValueError(word)
    return percent


def parse_amount(word):
    match = _match(r"([0-9]+)(?:\.([0-9]{2}))?", word)
    return int(match[1]) * 100 + int(match[2] or 0)


def parse_day(word):
    match = _match(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", word)
    return date(int(match[1]), int(match[2]), int(match[3])).toordinal()


def parse_extra(word):
    """An extra of a stay, NAME or NAME:COUNT, as (name, count)."""
    match = _match(rf"({NAME})(?::({INTEGER}))?", word)
    return match[1], int(match[2] or 1)


def format_amount(cents):
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02}"


def format_day(day):
    return date.fromordinal(day).isoformat()


def percent_of(cents, percent):
    """That part of a sum that is not negative, rounded to cents, half a cent up."""
    return (cents * percent + 50) // 100
