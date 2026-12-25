"""Numbers and amounts of items. The parsers raise ValueError for a wrong form."""

import re
from dataclasses import dataclass
from enum import IntEnum
from fractions import Fraction
from typing import NamedTuple

from measures.words import parse_item


class Kind(IntEnum):
    """What an amount measures, in the order used for sorting."""

    MASS = 0
    VOLUME = 1
    COUNT = 2


# The kind of each unit and how many g or ml it is.
_UNITS = {
    "g": (Kind.MASS, 1),
    "kg": (Kind.MASS, 1000),
    "ml": (Kind.VOLUME, 1),
    "l": (Kind.VOLUME, 1000),
    "tsp": (Kind.VOLUME, 5),
    "tbsp": (Kind.VOLUME, 15),
    "cup": (Kind.VOLUME, 240),
}
_BASE_UNITS = {Kind.MASS: "g", Kind.VOLUME: "ml"}
_LARGE_UNITS = {Kind.MASS: "kg", Kind.VOLUME: "l"}
_LARGE = 1000

_NUMBER = re.compile(r"(?P<whole>[0-9]+)(?: (?P<extra>[0-9]+/[0-9]+))?|[0-9]+\.[0-9]+|[0-9]+/[0-9]+")
_FIRST_WORDS = re.compile(r"(?P<number>[0-9]+ [0-9]+/[0-9]+|[^ ]+)(?: (?P<rest>.*))?")


@dataclass(frozen=True)
class Amount:
    """A quantity in g, in ml or as a count."""

    quantity: Fraction
    kind: Kind

    def times(self, factor):
        return Amount(self.quantity * factor, self.kind)

    def __str__(self):
        """The amount as it is shown to people."""
        if self.kind is Kind.COUNT:
            return show_number(self.quantity)
        if self.quantity >= _LARGE:
            return f"{show_number(self.quantity / _LARGE)} {_LARGE_UNITS[self.kind]}"
        return f"{show_number(self.quantity)} {_BASE_UNITS[self.kind]}"

    def exact(self):
        """The amount as it is kept in the pantry file."""
        if self.kind is Kind.COUNT:
            return str(self.quantity)
        return f"{self.quantity} {_BASE_UNITS[self.kind]}"


class Entry(NamedTuple):
    """An item with the kind it is measured by; entries sort as in all lists."""

    item: str
    kind: Kind


def show_number(number):
    """A positive number rounded to two decimals, halves up, without zeros at the end."""
    hundredths = (200 * number.numerator + number.denominator) // (2 * number.denominator)
    whole, decimals = divmod(hundredths, 100)
    return f"{whole}.{decimals:02d}".rstrip("0").rstrip(".")


def split_number(text):
    """The number at the start of a single spaced text, and the text after it."""
    match = _FIRST_WORDS.fullmatch(text)
    if match is None:
        raise ValueError("a number is missing")
    return _parse_number(match["number"]), match["rest"] or ""


def _parse_number(text):
    match = _NUMBER.fullmatch(text)
    if match is None:
        raise ValueError(f"{text!r} is not a number")
    try:
        number = Fraction(match["whole"]) + Fraction(match["extra"] or 0) if match["whole"] else Fraction(text)
    except ZeroDivisionError:
        raise ValueError(f"{text!r} divides by 0") from None
    if number == 0:
        raise ValueError("a number is 0")
    return number


def _split_amount(text):
    """The amount at the start of a single spaced text, and the text after it."""
    number, rest = split_number(text)
    word, _, after_word = rest.partition(" ")
    if word in _UNITS:
        kind, size = _UNITS[word]
        return Amount(number * size, kind), after_word
    return Amount(number, Kind.COUNT), rest


def parse_amount(text):
    amount, rest = _split_amount(text)
    if rest:
        raise ValueError(f"{text!r} is not an amount")
    return amount


def parse_amount_of_item(text):
    """The amount and the item of `AMOUNT ITEM`."""
    amount, rest = _split_amount(text)
    return amount, parse_item(rest)
