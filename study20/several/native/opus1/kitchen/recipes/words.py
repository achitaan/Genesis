"""The smallest parts of files and arguments: names, tags and numbers."""

from fractions import Fraction

DIGITS = "0123456789"
LOWER_CASE = "abcdefghijklmnopqrstuvwxyz"
TAG_CHARACTERS = LOWER_CASE + DIGITS + "-"
NAME_CHARACTERS = LOWER_CASE + LOWER_CASE.upper() + DIGITS + " -'"

# Unit -> (kind, size in g or ml)
UNITS: dict[str, tuple[str, int]] = {
    "g": ("mass", 1),
    "kg": ("mass", 1000),
    "ml": ("volume", 1),
    "l": ("volume", 1000),
    "tsp": ("volume", 5),
    "tbsp": ("volume", 15),
    "cup": ("volume", 240),
}


def normalize(text: str) -> str:
    """Drops white space at the ends and makes every run of it one space."""
    return " ".join(text.split())


def consists_of(text: str, characters: str) -> bool:
    """Whether text is not empty and made of these characters only."""
    if text == "":
        return False
    for character in text:
        if character not in characters:
            return False
    return True


def is_name(text: str) -> bool:
    return consists_of(text, NAME_CHARACTERS)


def is_tag(text: str) -> bool:
    return consists_of(text, TAG_CHARACTERS)


def is_digits(text: str) -> bool:
    return consists_of(text, DIGITS)


def parse_whole(text: str) -> int:
    """The value of a whole number, or 0 if text is none."""
    if not is_digits(text):
        return 0
    return int(text)


def has_fraction_form(word: str) -> bool:
    slash = word.find("/")
    return slash > 0 and is_digits(word[:slash]) and is_digits(word[slash + 1:])


def parse_number_word(word: str) -> Fraction:
    """The value of a number of one word, or 0 if it is no number."""
    if is_digits(word):
        return Fraction(int(word), 1)
    if has_fraction_form(word):
        slash = word.find("/")
        below = int(word[slash + 1:])
        if below == 0:
            return Fraction(0, 1)
        return Fraction(int(word[:slash]), below)
    point = word.find(".")
    if point > 0 and is_digits(word[:point]) and is_digits(word[point + 1:]):
        decimals = word[point + 1:]
        return Fraction(int(word[:point] + decimals), 10 ** len(decimals))
    return Fraction(0, 1)


def number_length(words: list[str]) -> int:
    """How many words at the start belong to the number: 1 or 2."""
    if len(words) > 1 and is_digits(words[0]) and has_fraction_form(words[1]):
        return 2
    return 1


def parse_number(words: list[str]) -> Fraction:
    """The value of a number of one or two words, or 0 if it is no number."""
    if len(words) == 2:
        below = words[1][words[1].find("/") + 1:]
        if int(below) == 0:
            return Fraction(0, 1)
        return parse_number_word(words[0]) + parse_number_word(words[1])
    return parse_number_word(words[0])
