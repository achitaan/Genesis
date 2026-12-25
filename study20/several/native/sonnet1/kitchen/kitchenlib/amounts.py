"""Kinds of quantity, units, and how amounts are read and printed.

A quantity is kept in the base unit of its kind: g, ml or a plain count.
An entry is identified by the key (item in lower case, kind).
"""
from kitchenlib import words

MASS = 0
VOLUME = 1
COUNT = 2
KIND_NAMES = ["mass", "volume", "count"]

UNITS = {
    "g": (MASS, 1),
    "kg": (MASS, 1000),
    "ml": (VOLUME, 1),
    "l": (VOLUME, 1000),
    "tsp": (VOLUME, 5),
    "tbsp": (VOLUME, 15),
    "cup": (VOLUME, 240),
}


class Amount:
    def __init__(self, value, kind):
        self.value = value
        self.kind = kind


def take_amount(parts):
    """Read NUMBER [UNIT] from the front of a list of words.

    Returns (Amount, number of words used) or None.
    """
    number = words.take_number(parts)
    if number is None:
        return None
    value, used = number
    if used < len(parts) and parts[used] in UNITS:
        kind, scale = UNITS[parts[used]]
        return (Amount(value * scale, kind), used + 1)
    return (Amount(value, COUNT), used)


def parse_amount(text):
    """A whole text that is one amount, or None."""
    parts = words.normalize(text).split(" ")
    found = take_amount(parts)
    if found is None or found[1] != len(parts):
        return None
    return found[0]


def parse_amount_item(parts):
    """Words of the form AMOUNT ITEM: returns (Amount, item) or None."""
    found = take_amount(parts)
    if found is None:
        return None
    amount, used = found
    item = " ".join(parts[used:])
    if not words.is_name(item):
        return None
    return (amount, item)


def format_number(value):
    """Two decimals, halves up, without needless zeros."""
    top = value.numerator
    bottom = value.denominator
    cents = (top * 200 + bottom) // (2 * bottom)
    whole = cents // 100
    rest = cents % 100
    if rest == 0:
        return str(whole)
    if rest % 10 == 0:
        return str(whole) + "." + str(rest // 10)
    return str(whole) + "." + str(rest // 10) + str(rest % 10)


def format_amount(value, kind):
    if kind == COUNT:
        return format_number(value)
    small = "g" if kind == MASS else "ml"
    big = "kg" if kind == MASS else "l"
    if value >= 1000:
        return format_number(value / 1000) + " " + big
    return format_number(value) + " " + small


def format_entry(key, value):
    item, kind = key
    return format_amount(value, kind) + " " + item


def exact_line(key, value):
    """The line of a pantry file for one entry."""
    item, kind = key
    number = str(value.numerator)
    if value.denominator != 1:
        number = number + "/" + str(value.denominator)
    if kind == MASS:
        number = number + " g"
    elif kind == VOLUME:
        number = number + " ml"
    return number + " " + item
