"""Exact numbers, units and amounts."""
import math
import re
from fractions import Fraction

MASS, VOLUME, COUNT = 0, 1, 2
KIND_NAMES = ("mass", "volume", "count")
BASE_UNITS = ("g", "ml", "")
_BIG_UNITS = ("kg", "l", "")

UNITS = {
    "g": (MASS, 1), "kg": (MASS, 1000),
    "ml": (VOLUME, 1), "l": (VOLUME, 1000),
    "tsp": (VOLUME, 5), "tbsp": (VOLUME, 15), "cup": (VOLUME, 240),
}

_WHOLE = re.compile(r"[0-9]+")
_DECIMAL = re.compile(r"[0-9]+\.[0-9]+")
_FRACTION = re.compile(r"([0-9]+)/([0-9]+)")


def parse_whole(text):
    """A whole number of at least 1, or None."""
    if _WHOLE.fullmatch(text) and int(text) >= 1:
        return int(text)
    return None


def _fraction(word):
    match = _FRACTION.fullmatch(word)
    if not match or int(match[2]) == 0:
        return None
    return Fraction(int(match[1]), int(match[2]))


def split_number(words):
    """Read a NUMBER from the front of words: (value, rest) or None."""
    if not words:
        return None
    first, rest = words[0], words[1:]
    if _WHOLE.fullmatch(first):
        value = Fraction(int(first))
        if rest and _FRACTION.fullmatch(rest[0]):
            part = _fraction(rest[0])
            if part is None:
                return None
            value, rest = value + part, rest[1:]
    elif _DECIMAL.fullmatch(first):
        value = Fraction(first)
    else:
        value = _fraction(first)
    if value is None or value <= 0:
        return None
    return value, rest


def split_amount(words):
    """Read an AMOUNT from the front of words: (kind, value, rest) or None.

    The value is in the base unit of the kind (g, ml or a plain count).
    """
    number = split_number(words)
    if number is None:
        return None
    value, rest = number
    if rest and rest[0] in UNITS:
        kind, factor = UNITS[rest[0]]
        return kind, value * factor, rest[1:]
    return COUNT, value, rest


def format_number(value):
    """Two decimals, halves up, without zeros at the end."""
    hundredths = math.floor(value * 100 + Fraction(1, 2))
    whole, part = divmod(hundredths, 100)
    if part == 0:
        return str(whole)
    return "%d.%s" % (whole, ("%02d" % part).rstrip("0"))


def format_amount(kind, value):
    unit = BASE_UNITS[kind]
    if kind != COUNT and value >= 1000:
        value, unit = value / 1000, _BIG_UNITS[kind]
    number = format_number(value)
    return number + " " + unit if unit else number


def format_entry(item, kind, value):
    return "%s %s" % (format_amount(kind, value), item)
