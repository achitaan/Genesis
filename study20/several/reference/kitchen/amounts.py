"""Exact amounts of mass, volume and count, and how they are read and shown."""

import re
from fractions import Fraction

MASS, VOLUME, COUNT = "mass", "volume", "count"
KINDS = [MASS, VOLUME, COUNT]

UNITS = {
    "g": (MASS, Fraction(1)),
    "kg": (MASS, Fraction(1000)),
    "ml": (VOLUME, Fraction(1)),
    "l": (VOLUME, Fraction(1000)),
    "tsp": (VOLUME, Fraction(5)),
    "tbsp": (VOLUME, Fraction(15)),
    "cup": (VOLUME, Fraction(240)),
}
SMALL_UNIT = {MASS: "g", VOLUME: "ml", COUNT: ""}
LARGE_UNIT = {MASS: "kg", VOLUME: "l"}

NAME = re.compile(r"[A-Za-z0-9' -]+")
WHOLE = re.compile(r"[0-9]+")
DECIMAL = re.compile(r"[0-9]+\.[0-9]+")
FRACTION = re.compile(r"([0-9]+)/([0-9]+)")


class BadAmount(ValueError):
    pass


def parse_name(text):
    if not NAME.fullmatch(text):
        raise BadAmount(text)
    return text


def parse_whole(text):
    if not WHOLE.fullmatch(text) or int(text) == 0:
        raise BadAmount(text)
    return int(text)


def _fraction(word):
    match = FRACTION.fullmatch(word)
    if not match:
        return None
    if int(match.group(2)) == 0:
        raise BadAmount(word)
    return Fraction(int(match.group(1)), int(match.group(2)))


def take_number(words):
    """Split a list of words into a positive number and the words after it."""
    if not words:
        raise BadAmount("no number")
    first, rest = words[0], words[1:]
    if WHOLE.fullmatch(first):
        value = Fraction(int(first))
        extra = _fraction(rest[0]) if rest else None
        if extra is not None:
            value, rest = value + extra, rest[1:]
    elif DECIMAL.fullmatch(first):
        value = Fraction(first)
    else:
        value = _fraction(first)
    if not value:
        raise BadAmount(first)
    return value, rest


def take_amount(words):
    """Split words into (kind, amount in the small unit, words after it)."""
    value, rest = take_number(words)
    if rest and rest[0] in UNITS:
        kind, factor = UNITS[rest[0]]
        return kind, value * factor, rest[1:]
    return COUNT, value, rest


def parse_entry(text):
    """Read `AMOUNT ITEM`; returns ((item, kind), amount)."""
    kind, value, rest = take_amount(text.split())
    return (parse_name(" ".join(rest)).lower(), kind), value


def show_number(value):
    """At most two decimals, halves rounded up, no zeros at the end."""
    hundredths = int(value * 100 + Fraction(1, 2))
    text = f"{hundredths // 100}.{hundredths % 100:02d}"
    return text.rstrip("0").rstrip(".")


def show_amount(kind, value):
    unit = SMALL_UNIT[kind]
    if kind in LARGE_UNIT and value >= 1000:
        value, unit = value / 1000, LARGE_UNIT[kind]
    return f"{show_number(value)} {unit}".rstrip()


def entry_order(key):
    item, kind = key
    return item, KINDS.index(kind)
