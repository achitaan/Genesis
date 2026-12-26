"""Exact amounts: reading them, printing them, and collections of them."""

import re
from collections import namedtuple
from fractions import Fraction

from words import parse_name

MASS, VOLUME, COUNT = "mass", "volume", "count"
KINDS = (MASS, VOLUME, COUNT)

UNITS = {
    "g": (MASS, 1),
    "kg": (MASS, 1000),
    "ml": (VOLUME, 1),
    "l": (VOLUME, 1000),
    "tsp": (VOLUME, 5),
    "tbsp": (VOLUME, 15),
    "cup": (VOLUME, 240),
}

# For each kind the unit it is stored in, and the unit from 1000 of these on.
UNIT_NAMES = {MASS: ("g", "kg"), VOLUME: ("ml", "l")}

NUMBER = re.compile(r"(\d+)\.(\d+)|(\d+)/(\d+)|(\d+)(?: (\d+)/(\d+))?", re.ASCII)

# An amount in g, ml or pieces, according to its kind.
Amount = namedtuple("Amount", "value kind")


class Entry(namedtuple("Entry", "item kind")):
    """An item (in lower case) measured in one kind."""

    __slots__ = ()

    def sort_key(self):
        return self.item, KINDS.index(self.kind)


def split_number(text):
    """Takes the NUMBER at the start of text off; returns it and the rest."""
    match = NUMBER.match(text)
    if not match or text[match.end():match.end() + 1] not in ("", " "):
        raise ValueError(f"no number: {text!r}")
    whole, decimals, top, bottom, digits, mixed_top, mixed_bottom = match.groups()
    if decimals is not None:
        value = Fraction(f"{whole}.{decimals}")
    elif top is not None:
        value = _fraction(top, bottom)
    else:
        value = Fraction(int(digits))
        if mixed_top is not None:
            value += _fraction(mixed_top, mixed_bottom)
    if value <= 0:
        raise ValueError(f"not more than 0: {text!r}")
    return value, text[match.end():].strip()


def _fraction(top, bottom):
    if int(bottom) == 0:
        raise ValueError("division by zero")
    return Fraction(int(top), int(bottom))


def _split_amount(text):
    value, rest = split_number(text)
    word, _, after = rest.partition(" ")
    if word in UNITS:
        kind, factor = UNITS[word]
        return Amount(value * factor, kind), after
    return Amount(value, COUNT), rest


def parse_amount(text):
    """Reads an AMOUNT that stands alone, such as `1.5 kg`."""
    amount, rest = _split_amount(text)
    if rest:
        raise ValueError(f"not an amount: {text!r}")
    return amount


def parse_amount_item(text):
    """Reads `AMOUNT ITEM`; returns the entry and its value."""
    amount, rest = _split_amount(text)
    return Entry(parse_name(rest).lower(), amount.kind), amount.value


def format_number(value):
    """Rounds to two decimals, halves up, without zeros at the end."""
    hundredths = (value * 100 + Fraction(1, 2)).__floor__()
    text = f"{hundredths // 100}.{hundredths % 100:02d}"
    return text.rstrip("0").rstrip(".")


def format_amount(value, kind):
    if kind == COUNT:
        return format_number(value)
    small, large = UNIT_NAMES[kind]
    if value >= 1000:
        return f"{format_number(value / 1000)} {large}"
    return f"{format_number(value)} {small}"


def format_entry(entry, value):
    return f"{format_amount(value, entry.kind)} {entry.item}"


def format_exact(entry, value):
    """The form of the pantry file, which loses nothing."""
    unit = "" if entry.kind == COUNT else UNIT_NAMES[entry.kind][0] + " "
    return f"{value} {unit}{entry.item}"


class Stock:
    """How much there is of each entry; entries with nothing are absent."""

    def __init__(self):
        self._values = {}

    def add(self, entry, value):
        self._values[entry] = self.value(entry) + value

    def value(self, entry):
        return self._values.get(entry, Fraction(0))

    def without(self, other):
        """What remains when other is taken away, as far as it is there."""
        rest = Stock()
        for entry, value in self._values.items():
            if value > other.value(entry):
                rest.add(entry, value - other.value(entry))
        return rest

    def entries(self):
        """All pairs of entry and value, sorted."""
        return sorted(self._values.items(), key=lambda pair: pair[0].sort_key())

    def __len__(self):
        return len(self._values)
