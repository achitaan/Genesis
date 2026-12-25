"""Exact amounts by mass, volume or count, and how they are printed."""

from fractions import Fraction

from recipes.words import UNITS, is_name, number_length, parse_number

KINDS = ["mass", "volume", "count"]


class Amount:
    """An exact amount in g, ml or without unit, depending on its kind."""

    def __init__(self, kind: str, value: Fraction) -> None:
        self.kind = kind
        self.value = value


class Ingredient:
    """An amount of an item; the item is in lower case."""

    def __init__(self, amount: Amount, item: str) -> None:
        self.amount = amount
        self.item = item


def parse_amount(text: str) -> Amount | None:
    """Reads `NUMBER` or `NUMBER UNIT`; None if text is neither."""
    words = text.split(" ")
    length = number_length(words)
    value = parse_number(words[:length])
    if value <= 0 or len(words) > length + 1:
        return None
    if len(words) == length:
        return Amount("count", value)
    unit = words[length]
    if unit not in UNITS:
        return None
    kind, size = UNITS[unit]
    return Amount(kind, value * size)


def parse_ingredient(text: str) -> Ingredient | None:
    """Reads `AMOUNT ITEM`; None if text is not of this form."""
    words = text.split(" ")
    length = number_length(words)
    if len(words) > length and words[length] in UNITS:
        length += 1
    amount = parse_amount(" ".join(words[:length]))
    item = " ".join(words[length:])
    if amount is None or not is_name(item):
        return None
    return Ingredient(amount, item.lower())


def format_rounded(value: Fraction) -> str:
    """The number with at most two decimals, halves rounded up."""
    hundredths = (value.numerator * 200 + value.denominator) // (value.denominator * 2)
    whole = hundredths // 100
    decimals = str(hundredths % 100 + 100)[1:].rstrip("0")
    if decimals == "":
        return str(whole)
    return f"{whole}.{decimals}"


def format_amount(amount: Amount) -> str:
    if amount.kind == "count":
        return format_rounded(amount.value)
    small, large = ("g", "kg") if amount.kind == "mass" else ("ml", "l")
    if amount.value >= 1000:
        return format_rounded(amount.value / 1000) + " " + large
    return format_rounded(amount.value) + " " + small


def format_ingredient(ingredient: Ingredient) -> str:
    return format_amount(ingredient.amount) + " " + ingredient.item


def format_exact(ingredient: Ingredient) -> str:
    """The form of the pantry file, without any rounding."""
    value = ingredient.amount.value
    number = str(value.numerator)
    if value.denominator != 1:
        number += "/" + str(value.denominator)
    if ingredient.amount.kind == "mass":
        number += " g"
    elif ingredient.amount.kind == "volume":
        number += " ml"
    return number + " " + ingredient.item
