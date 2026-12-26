"""White space, names and whole numbers. The parsers raise ValueError for a wrong form."""

import re

_SPACE_RUN = re.compile("[ \t\r\n\f\v]+")
_NAME = re.compile(r"(?:[^\W_]|[ '-])+")
_WHOLE_NUMBER = re.compile("[0-9]+")


def single_spaced(text):
    """The text without white space at its ends, runs of it being one space."""
    return _SPACE_RUN.sub(" ", text).strip(" ")


def parse_name(text):
    """The name of a recipe, item or aisle; the text is single spaced."""
    if not _NAME.fullmatch(text):
        raise ValueError(f"{text!r} is not a name")
    return text


def parse_item(text):
    return parse_name(text).lower()


def parse_whole_number(text):
    if not _WHOLE_NUMBER.fullmatch(text) or int(text) == 0:
        raise ValueError(f"{text!r} is not a whole number from 1")
    return int(text)
