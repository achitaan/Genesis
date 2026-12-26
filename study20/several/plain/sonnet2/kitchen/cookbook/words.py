"""The words of input lines and arguments: white space, names, tags, numbers."""
import re
from fractions import Fraction

_TAG = re.compile(r"[a-z0-9-]+")
_WHOLE = re.compile(r"[0-9]+")
_FRACTION = re.compile(r"[0-9]+/[0-9]+")
_DECIMAL = re.compile(r"[0-9]+\.[0-9]+")


def normalize(text):
    """Drop white space at the ends; a run of spaces and tabs is one space."""
    return re.sub(r"[ \t]+", " ", text.strip())


def parse_name(text):
    """The name of a recipe, item or aisle."""
    if not text or not all(c.isalpha() or c in "0123456789 -'" for c in text):
        raise ValueError(f"not a name: {text!r}")
    return text


def parse_tag(text):
    if not _TAG.fullmatch(text):
        raise ValueError(f"not a tag: {text!r}")
    return text


def parse_whole(text):
    if not _WHOLE.fullmatch(text) or int(text) < 1:
        raise ValueError(f"not a whole number: {text!r}")
    return int(text)


def split_number(words):
    """Take the NUMBER at the start of words; returns (number, other words)."""
    if not words:
        raise ValueError("number missing")
    first, rest = words[0], words[1:]
    if _WHOLE.fullmatch(first):
        number = Fraction(int(first))
        if rest and _FRACTION.fullmatch(rest[0]):
            number += _fraction(rest[0])
            rest = rest[1:]
    elif _FRACTION.fullmatch(first):
        number = _fraction(first)
    elif _DECIMAL.fullmatch(first):
        number = Fraction(first)
    else:
        raise ValueError(f"not a number: {first!r}")
    if number <= 0:
        raise ValueError("number must be more than 0")
    return number, rest


def _fraction(word):
    numerator, denominator = map(int, word.split("/"))
    if denominator == 0:
        raise ValueError("division by 0")
    return Fraction(numerator, denominator)
