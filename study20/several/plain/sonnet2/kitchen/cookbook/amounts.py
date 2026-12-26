"""Amounts and collections of entries.

A kind is mass (kept in g), volume (in ml) or count. An entry is the key
(item in lower case, kind); sorting entries gives the order of the output.
"""
from collections import defaultdict
from fractions import Fraction
from typing import NamedTuple

from .words import parse_name, split_number

MASS, VOLUME, COUNT = 0, 1, 2
KIND_NAMES = ("mass", "volume", "count")
_BASE_UNITS = ("g", "ml", "")
_BIG_UNITS = ("kg", "l", "")
_UNITS = {
    "g": (MASS, 1), "kg": (MASS, 1000),
    "ml": (VOLUME, 1), "l": (VOLUME, 1000),
    "tsp": (VOLUME, 5), "tbsp": (VOLUME, 15), "cup": (VOLUME, 240),
}


class Amount(NamedTuple):
    kind: int
    quantity: Fraction  # in the base unit of the kind


class Ingredient(NamedTuple):
    amount: Amount
    item: str  # in lower case

    @property
    def entry(self):
        return self.item, self.amount.kind


def _split_amount(words):
    number, rest = split_number(words)
    if rest and rest[0] in _UNITS:
        kind, factor = _UNITS[rest[0]]
        return Amount(kind, number * factor), rest[1:]
    return Amount(COUNT, number), rest


def parse_amount(text):
    """AMOUNT alone, from normalized text."""
    amount, rest = _split_amount(text.split())
    if rest:
        raise ValueError(f"not an amount: {text!r}")
    return amount


def parse_ingredient(text):
    """AMOUNT ITEM, from normalized text."""
    amount, rest = _split_amount(text.split())
    return Ingredient(amount, parse_name(" ".join(rest)).lower())


def new_totals():
    """A mapping entry -> quantity."""
    return defaultdict(Fraction)


def round_number(number):
    """Two decimals, halves up, without zeros at the end."""
    hundredths = (200 * number.numerator + number.denominator) // (2 * number.denominator)
    whole, rest = divmod(hundredths, 100)
    return f"{whole}.{rest:02d}".rstrip("0").rstrip(".")


def format_amount(kind, quantity):
    unit = _BASE_UNITS[kind]
    if kind != COUNT and quantity >= 1000:
        unit = _BIG_UNITS[kind]
        quantity /= 1000
    number = round_number(quantity)
    return f"{number} {unit}" if unit else number


def format_entry(entry, quantity):
    """AMOUNT ITEM."""
    item, kind = entry
    return f"{format_amount(kind, quantity)} {item}"


def format_exact(entry, quantity):
    """The line of a pantry file."""
    item, kind = entry
    return " ".join(filter(None, [str(quantity), _BASE_UNITS[kind], item]))


def can_be_written(ingredient):
    """Whether a pantry line can say this: a count of `g x` would read as grams."""
    return ingredient.amount.kind != COUNT or ingredient.item.split()[0] not in _UNITS
