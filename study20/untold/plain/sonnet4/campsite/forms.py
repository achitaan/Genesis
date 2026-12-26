"""The forms of words and the printing of values."""
import datetime
import re

NAME = r'[a-z][a-z0-9-]*'
INTEGER = r'[1-9][0-9]*'
PITCH = r'[A-Z][1-9][0-9]*'
BLANKS = r'[ \t\r]+'


def is_name(word):
    return re.fullmatch(NAME, word) is not None


def is_pitch(word):
    return re.fullmatch(PITCH, word) is not None


def integer(word):
    """The value of an INTEGER, or None."""
    return int(word) if re.fullmatch(INTEGER, word) else None


def percent(word):
    match = re.fullmatch(r'(0|[1-9][0-9]*)%', word)
    if match and int(match[1]) <= 100:
        return int(match[1])
    return None


def amount(word):
    """An AMOUNT in cents, or None."""
    match = re.fullmatch(r'([0-9]+)(?:\.([0-9]{2}))?', word)
    return int(match[1]) * 100 + int(match[2] or 0) if match else None


def date(word):
    """A DATE as a day number, or None."""
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', word):
        return None
    try:
        return datetime.date.fromisoformat(word).toordinal()
    except ValueError:
        return None


def show_date(day):
    return datetime.date.fromordinal(day).isoformat()


def money(cents):
    sign = '-' if cents < 0 else ''
    return '%s%d.%02d' % (sign, *divmod(abs(cents), 100))


def share(cents, pct):
    """pct percent of an amount, half a cent up."""
    return (cents * pct + 50) // 100


def amount_line(text, value):
    return '  %-28s%10s' % (text, value)
