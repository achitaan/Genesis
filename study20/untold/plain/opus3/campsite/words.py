"""The forms of words: names, numbers, sums of money and dates.

Money is kept as whole cents and a day as its ordinal number, so both are plain integers.
Every parse function raises BadForm if the word does not have the form.
"""

import re
from datetime import date


class BadForm(Exception):
    """A word or a line does not have the required form."""


def _match(pattern, word):
    match = re.fullmatch(pattern, word)
    if not match:
        raise BadForm(word)
    return match


def split_blanks(text):
    return [word for word in re.split(r"[ \t]+", text) if word]


def parse_name(word):
    return _match(r"[a-z][a-z0-9-]*", word)[0]


def parse_integer(word):
    return int(_match(r"[1-9][0-9]*", word)[0])


def is_pitch(word):
    return re.fullmatch(r"[A-Z][1-9][0-9]*", word) is not None


def parse_pitches(word):
    """The pitches meant by a single pitch or by a range such as T3-T9."""
    if is_pitch(word):
        return [word]
    match = _match(r"([A-Z])([1-9][0-9]*)-\1([1-9][0-9]*)", word)
    first, last = int(match[2]), int(match[3])
    if last < first:
        raise BadForm(word)
    return [f"{match[1]}{number}" for number in range(first, last + 1)]


def parse_percent(word):
    percent = int(_match(r"(0|[1-9][0-9]{0,2})%", word)[1])
    if percent > 100:
        raise BadForm(word)
    return percent


def parse_amount(word):
    match = _match(r"([0-9]+)(?:\.([0-9]{2}))?", word)
    return int(match[1]) * 100 + int(match[2] or 0)


def format_amount(cents):
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02}"


def parse_date(word):
    match = _match(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", word)
    try:
        return date(*map(int, match.groups())).toordinal()
    except ValueError:
        raise BadForm(word) from None


def format_date(day):
    return date.fromordinal(day).isoformat()


def percentage_of(cents, percent):
    """`percent` of a sum, half a cent rounded up."""
    return (cents * percent + 50) // 100
