"""The forms of names, tags and numbers."""

from fractions import Fraction

DIGITS = "0123456789"
TAG_CHARACTERS = "abcdefghijklmnopqrstuvwxyz0123456789-"


class FormError(Exception):
    """A text does not have the form it should have."""


def normalize(text: str) -> str:
    """The text without white space at its ends and with single spaces."""
    return " ".join(text.split())


def is_digits(text: str) -> bool:
    return text != "" and all(char in DIGITS for char in text)


def parse_name(text: str) -> str:
    """Checks the normalized name of a recipe, item or aisle."""
    if not text:
        raise FormError("a name is missing")
    for char in text:
        if not (char.isalpha() or char in DIGITS or char in " -'"):
            raise FormError(f"{char!r} in a name")
    return text


def is_tag(text: str) -> bool:
    return text != "" and all(char in TAG_CHARACTERS for char in text)


def parse_whole_number(text: str) -> int:
    if not is_digits(text) or int(text) < 1:
        raise FormError(f"{text!r} is not a whole number")
    return int(text)


def _is_fraction(word: str) -> bool:
    top, slash, bottom = word.partition("/")
    return slash != "" and is_digits(top) and is_digits(bottom)


def _parse_fraction(word: str) -> Fraction:
    top, _, bottom = word.partition("/")
    if int(bottom) == 0:
        raise FormError("a fraction with 0 below")
    return Fraction(int(top), int(bottom))


def _parse_decimal(word: str) -> Fraction:
    """A number such as `2` or `0.5`."""
    whole, point, decimals = word.partition(".")
    if not is_digits(whole) or (point and not is_digits(decimals)):
        raise FormError(f"{word!r} is not a number")
    return Fraction(int(whole + decimals), 10 ** len(decimals))


def split_number(text: str) -> tuple[Fraction, str]:
    """Splits a normalized text into the number it starts with and the rest."""
    words = text.split(" ")
    if _is_fraction(words[0]):
        number = _parse_fraction(words[0])
        used = 1
    else:
        number = _parse_decimal(words[0])
        used = 1
        if is_digits(words[0]) and len(words) > 1 and _is_fraction(words[1]):
            number += _parse_fraction(words[1])
            used = 2
    if number <= 0:
        raise FormError("a number is 0")
    return (number, " ".join(words[used:]))
