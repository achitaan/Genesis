"""The forms of words, and how money is written."""
import datetime
import re

NAME = r"[a-z][a-z0-9-]*"
INTEGER = r"[1-9][0-9]*"
PITCH = r"[A-Z][1-9][0-9]*"


class BadWord(Exception):
    """A word does not have its form."""


def matched(pattern, word):
    match = re.fullmatch(pattern, word)
    if match is None:
        raise BadWord(word)
    return match


def name(word):
    return matched(NAME, word).group()


def integer(word):
    return int(matched(INTEGER, word).group())


def percent(word):
    value = int(matched(r"(0|[1-9][0-9]*)%", word)[1])
    if value > 100:
        raise BadWord(word)
    return value


def amount(word):
    """An AMOUNT as a number of cents."""
    match = matched(r"([0-9]+)(?:\.([0-9]{2}))?", word)
    return int(match[1]) * 100 + int(match[2] or 0)


def date(word):
    match = matched(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", word)
    try:
        return datetime.date(*map(int, match.groups()))
    except ValueError:
        raise BadWord(word)


def money(cents):
    sign = "-" if cents < 0 else ""
    return "%s%d.%02d" % ((sign,) + divmod(abs(cents), 100))


def share(cents, per_cent):
    """per_cent of a sum, rounded to cents, half a cent up."""
    return (cents * per_cent + 50) // 100
