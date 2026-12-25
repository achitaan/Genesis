"""Amounts: a number with a unit, held in g, ml or as a count."""
from fractions import Fraction

from data.words import read_number

MASS = 0
VOLUME = 1
COUNT = 2
KIND_NAMES = ["mass", "volume", "count"]
UNITS = ["g", "kg", "ml", "l", "tsp", "tbsp", "cup"]
UNIT_KINDS = [MASS, MASS, VOLUME, VOLUME, VOLUME, VOLUME, VOLUME]
UNIT_SIZES = [1, 1000, 1, 1000, 5, 15, 240]


class Amount:
    """`used` is the number of words it took; 0 means there was none."""

    def __init__(self, value: Fraction, kind: int, used: int):
        self.value = value
        self.kind = kind
        self.used = used


def read_amount(words: list[str]) -> Amount:
    number = read_number(words)
    if number.used == 0:
        return Amount(Fraction(0), COUNT, 0)
    used = number.used
    if used < len(words) and words[used] in UNITS:
        unit = UNITS.index(words[used])
        return Amount(number.value * UNIT_SIZES[unit], UNIT_KINDS[unit], used + 1)
    return Amount(number.value, COUNT, used)


def format_number(value: Fraction) -> str:
    """Two decimals, halves up, without zeros at the end."""
    hundredths = (value.numerator * 200 + value.denominator) // (2 * value.denominator)
    text = str(hundredths // 100) + "." + str(hundredths % 100).rjust(2, "0")
    return text.rstrip("0").rstrip(".")


def format_amount(value: Fraction, kind: int) -> str:
    if kind == COUNT:
        return format_number(value)
    small = "g" if kind == MASS else "ml"
    large = "kg" if kind == MASS else "l"
    if value >= 1000:
        return format_number(value / 1000) + " " + large
    return format_number(value) + " " + small


def exact_text(value: Fraction, kind: int) -> str:
    """The form written to the pantry file."""
    text = str(value.numerator)
    if value.denominator != 1:
        text += "/" + str(value.denominator)
    if kind == MASS:
        text += " g"
    elif kind == VOLUME:
        text += " ml"
    return text
