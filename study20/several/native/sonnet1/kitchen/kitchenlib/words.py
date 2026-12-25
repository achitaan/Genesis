"""Words, names and numbers as every input writes them."""
from fractions import Fraction

LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"
NAME_CHARS = LETTERS + DIGITS + " -'"
TAG_CHARS = "abcdefghijklmnopqrstuvwxyz" + DIGITS + "-"


def normalize(text):
    """Drop outer white space and join runs of spaces and tabs."""
    parts = text.strip().replace("\t", " ").split(" ")
    return " ".join([part for part in parts if part != ""])


def made_of(text, chars):
    if text == "":
        return False
    for char in text:
        if char not in chars:
            return False
    return True


def is_name(text):
    return made_of(text, NAME_CHARS)


def is_tag(text):
    return made_of(text, TAG_CHARS)


def parse_whole(text):
    """A whole number of at least 1, or None."""
    if not made_of(text, DIGITS):
        return None
    value = int(text)
    if value < 1:
        return None
    return value


def looks_like_fraction(word):
    pieces = word.split("/")
    return len(pieces) == 2 and made_of(pieces[0], DIGITS) and made_of(pieces[1], DIGITS)


def fraction_value(word):
    """The value of digits/digits, or None for a zero denominator."""
    pieces = word.split("/")
    bottom = int(pieces[1])
    if bottom == 0:
        return None
    return Fraction(int(pieces[0]), bottom)


def decimal_value(word):
    pieces = word.split(".")
    if len(pieces) != 2:
        return None
    if not made_of(pieces[0], DIGITS) or not made_of(pieces[1], DIGITS):
        return None
    return Fraction(int(pieces[0] + pieces[1]), 10 ** len(pieces[1]))


def take_number(words):
    """Read a NUMBER from the front of `words`.

    Returns (value, number of words used), or None if there is no valid one.
    """
    if len(words) == 0:
        return None
    first = words[0]
    used = 1
    value = None
    if made_of(first, DIGITS):
        value = Fraction(int(first))
        if len(words) > 1 and looks_like_fraction(words[1]):
            rest = fraction_value(words[1])
            if rest is None:
                return None
            value = value + rest
            used = 2
    elif looks_like_fraction(first):
        value = fraction_value(first)
    else:
        value = decimal_value(first)
    if value is None or value <= 0:
        return None
    return (value, used)
