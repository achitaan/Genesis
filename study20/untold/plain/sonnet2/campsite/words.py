"""The forms of single words, and how sums of money are printed."""
import datetime
import re

from errors import BadWord


def _match(pattern, text):
    match = re.fullmatch(pattern, text)
    if not match:
        raise BadWord(text)
    return match


def name(text):
    _match(r"[a-z][a-z0-9-]*", text)
    return text


def integer(text):
    _match(r"[1-9][0-9]*", text)
    return int(text)


def pitch(text):
    _match(r"[A-Z][1-9][0-9]*", text)
    return text


def percent(text):
    return int(_match(r"(0|[1-9][0-9]?|100)%", text).group(1))


def amount(text):
    """An AMOUNT, in cents."""
    match = _match(r"([0-9]+)(?:\.([0-9]{2}))?", text)
    return int(match.group(1)) * 100 + int(match.group(2) or 0)


def date(text):
    match = _match(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", text)
    try:
        return datetime.date(*map(int, match.groups()))
    except ValueError:
        raise BadWord(text)


def money(cents):
    sign = "-" if cents < 0 else ""
    return "%s%d.%02d" % ((sign,) + divmod(abs(cents), 100))


def part_of(cents, percentage):
    """percentage of cents, half a cent up."""
    return (cents * percentage + 50) // 100
