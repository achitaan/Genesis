"""Amounts of items: their kinds, their units and how they are written."""

from fractions import Fraction

from words import FormError, parse_name, split_number

# The kinds, in the order in which they are sorted.
MASS = 0
VOLUME = 1
COUNT = 2
KIND_NAMES = ["mass", "volume", "count"]

# The size of each unit in g or ml.
MASS_UNITS = {"g": 1, "kg": 1000}
VOLUME_UNITS = {"ml": 1, "l": 1000, "tsp": 5, "tbsp": 15, "cup": 240}

SMALL_UNITS = ["g", "ml", ""]
LARGE_UNITS = ["kg", "l", ""]
LARGE_SIZE = 1000

Entry = tuple[str, int]  # an item in lower case and one of its kinds
Stock = dict[Entry, Fraction]  # how much there is of each entry, in g, ml or pieces


class Amount:
    """A quantity in g, in ml or in pieces, depending on its kind."""

    def __init__(self, quantity: Fraction, kind: int) -> None:
        self.quantity = quantity
        self.kind = kind


def _split_amount(text: str) -> tuple[Amount, str]:
    """Splits a normalized text into its amount and what follows."""
    number, rest = split_number(text)
    word, _, after_word = rest.partition(" ")
    if word in MASS_UNITS:
        return (Amount(number * MASS_UNITS[word], MASS), after_word)
    if word in VOLUME_UNITS:
        return (Amount(number * VOLUME_UNITS[word], VOLUME), after_word)
    return (Amount(number, COUNT), rest)


def parse_amount(text: str) -> Amount:
    """An amount that stands alone."""
    amount, rest = _split_amount(text)
    if rest:
        raise FormError(f"{rest!r} after an amount")
    return amount


def parse_amount_and_item(text: str) -> tuple[Amount, str]:
    """`AMOUNT ITEM`; the item comes in lower case."""
    amount, rest = _split_amount(text)
    return (amount, parse_name(rest).lower())


def add_to_stock(stock: Stock, entry: Entry, quantity: Fraction) -> None:
    stock[entry] = stock.get(entry, Fraction(0)) + quantity


def missing_from(stock: Stock, needed: Stock) -> Stock:
    """What the stock lacks of the needed entries."""
    result: Stock = {}
    for entry, quantity in needed.items():
        lacking = quantity - stock.get(entry, Fraction(0))
        if lacking > 0:
            result[entry] = lacking
    return result


def show_number(number: Fraction) -> str:
    """The number rounded to two decimals, halves up, without zeros at the end."""
    hundredths = (200 * number.numerator + number.denominator) // (2 * number.denominator)
    whole = hundredths // 100
    decimals = str(hundredths % 100).rjust(2, "0").rstrip("0")
    return f"{whole}.{decimals}" if decimals else str(whole)


def _with_unit(number: str, unit: str) -> str:
    return f"{number} {unit}" if unit else number


def show_amount(quantity: Fraction, kind: int) -> str:
    """The amount for people, such as `1.5 kg`."""
    if kind != COUNT and quantity >= LARGE_SIZE:
        return _with_unit(show_number(quantity / LARGE_SIZE), LARGE_UNITS[kind])
    return _with_unit(show_number(quantity), SMALL_UNITS[kind])


def show_entry(entry: Entry, quantity: Fraction) -> str:
    return f"{show_amount(quantity, entry[1])} {entry[0]}"


def write_entry(entry: Entry, quantity: Fraction) -> str:
    """The exact form for the pantry file, such as `400/3 ml milk`."""
    number = str(quantity.numerator)
    if quantity.denominator != 1:
        number = f"{number}/{quantity.denominator}"
    return f"{_with_unit(number, SMALL_UNITS[entry[1]])} {entry[0]}"
