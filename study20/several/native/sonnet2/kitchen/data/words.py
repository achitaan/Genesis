"""Words, names and numbers as section 2 defines them."""
from fractions import Fraction

DIGITS = "0123456789"
NAME_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ -'" + DIGITS
TAG_CHARS = "abcdefghijklmnopqrstuvwxyz-" + DIGITS


def normalize(text: str) -> str:
    """Trims, and makes each run of spaces and tabs one space."""
    words = text.strip().replace("\t", " ").split(" ")
    return " ".join([word for word in words if word != ""])


def made_of(text: str, allowed: str) -> bool:
    if text == "":
        return False
    for char in text:
        if char not in allowed:
            return False
    return True


def is_name(text: str) -> bool:
    return made_of(text, NAME_CHARS) and text.strip() != ""


def is_tag(text: str) -> bool:
    return made_of(text, TAG_CHARS)


def is_whole(text: str) -> bool:
    return made_of(text, DIGITS) and text.strip("0") != ""


def is_fraction_form(word: str) -> bool:
    parts = word.split("/")
    return len(parts) == 2 and made_of(parts[0], DIGITS) and made_of(parts[1], DIGITS)


class Number:
    """A number read from the start of a list of words."""

    def __init__(self, value: Fraction, used: int):
        self.value = value
        self.used = used


def no_number() -> Number:
    return Number(Fraction(0), 0)


def fraction_of(word: str) -> Fraction:
    """digits/digits; zero if the denominator is zero."""
    parts = word.split("/")
    bottom = int(parts[1])
    if bottom == 0:
        return Fraction(0)
    return Fraction(int(parts[0]), bottom)


def read_number(words: list[str]) -> Number:
    """The NUMBER at the start; `used` is 0 if there is none."""
    if len(words) == 0:
        return no_number()
    first = words[0]
    value = Fraction(0)
    used = 1
    if made_of(first, DIGITS):
        value = Fraction(int(first))
        if len(words) > 1 and is_fraction_form(words[1]):
            if int(words[1].split("/")[1]) == 0:
                return no_number()
            value += fraction_of(words[1])
            used = 2
    elif is_fraction_form(first):
        value = fraction_of(first)
    else:
        parts = first.split(".")
        if len(parts) != 2 or not made_of(parts[0], DIGITS) or not made_of(parts[1], DIGITS):
            return no_number()
        value = Fraction(int(parts[0] + parts[1]), 10 ** len(parts[1]))
    if value <= 0:
        return no_number()
    return Number(value, used)
