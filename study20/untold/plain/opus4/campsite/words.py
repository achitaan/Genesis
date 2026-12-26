"""The forms of single words, shared by site.txt and the commands.

Every parse function returns the value, or raises ValueError if the word does
not have the form. Money is always a whole number of cents, a date is the
number of its day (date.toordinal), so that nights can simply be counted.
"""
import re
from datetime import date

NAME = r"[a-z][a-z0-9-]*"
INTEGER = r"[1-9][0-9]*"
PITCH = r"[A-Z]" + INTEGER


def _match(pattern, word):
    match = re.fullmatch(pattern, word)
    if match is None:
        raise ValueError(word)
    return match


def split_blanks(text):
    return [word for word in re.split(r"[ \t]+", text) if word]


def is_pitch(word):
    return re.fullmatch(PITCH, word) is not None


def parse_name(word):
    return _match(NAME, word).group()


def parse_pitch(word):
    return _match(PITCH, word).group()


def parse_integer(word):
    return int(_match(INTEGER, word).group())


def parse_percent(word):
    percent = int(_match(r"(0|" + INTEGER + r")%", word).group(1))
    if percent > 100:
        raise ValueError(word)
    return percent


def parse_amount(word):
    match = _match(r"([0-9]+)(?:\.([0-9]{2}))?", word)
    return int(match.group(1)) * 100 + int(match.group(2) or 0)


def parse_date(word):
    parts = _match(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", word).groups()
    return date(*map(int, parts)).toordinal()


def format_date(day):
    return date.fromordinal(day).isoformat()


def format_money(cents):
    sign = "-" if cents < 0 else ""
    return "%s%d.%02d" % ((sign,) + divmod(abs(cents), 100))


def percent_of(cents, percent):
    """A percentage of a sum that is not negative, half a cent rounded up."""
    return (cents * percent + 50) // 100
