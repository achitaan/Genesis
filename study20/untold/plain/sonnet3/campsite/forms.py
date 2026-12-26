"""The forms of the words, and how values are printed."""
import datetime
import re

NAME = re.compile(r"[a-z][a-z0-9-]*\Z")
INTEGER = re.compile(r"[1-9][0-9]*\Z")
PITCH = re.compile(r"[A-Z][1-9][0-9]*\Z")
PERCENT = re.compile(r"(0|[1-9][0-9]?|100)%\Z")
AMOUNT = re.compile(r"([0-9]+)(?:\.([0-9]{2}))?\Z")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")


def check(pattern, word):
    if not pattern.match(word):
        raise ValueError(word)
    return word


def integer(word):
    return int(check(INTEGER, word))


def percent(word):
    return int(check(PERCENT, word)[:-1])


def cents(word):
    match = AMOUNT.match(word)
    if not match:
        raise ValueError(word)
    return int(match.group(1)) * 100 + int(match.group(2) or 0)


def date(word):
    """A date as an ordinal day number."""
    return datetime.date.fromisoformat(check(DATE, word)).toordinal()


def show_date(day):
    return datetime.date.fromordinal(day).isoformat()


def money(value):
    sign = "-" if value < 0 else ""
    return "%s%d.%02d" % ((sign,) + divmod(abs(value), 100))


def share(value, pct):
    """pct percent of value in cents, half a cent up."""
    return (value * pct + 50) // 100


def amount_line(text, amount):
    if not isinstance(amount, str):
        amount = money(amount)
    return "  %s%s" % (text.ljust(28), amount.rjust(10))
