"""White space, names and whole numbers as used in files and arguments."""

import re

NAME = re.compile(r"[A-Za-z0-9 '-]+")
TAG = re.compile(r"[a-z0-9-]+")
DIGITS = re.compile(r"[0-9]+")


def squeeze(text):
    """Drops white space at the ends and makes runs of it one space."""
    return re.sub(r"[ \t]+", " ", text.strip())


def parse_name(text):
    """Returns the name in text; raises ValueError if it is not one."""
    name = text.strip()
    if not NAME.fullmatch(name):
        raise ValueError(f"not a name: {text!r}")
    return name


def parse_tag(text):
    if not TAG.fullmatch(text):
        raise ValueError(f"not a tag: {text!r}")
    return text


def parse_whole(text):
    """Returns a whole number of at least 1; raises ValueError."""
    if not DIGITS.fullmatch(text) or int(text) < 1:
        raise ValueError(f"not a whole number: {text!r}")
    return int(text)


def split_list(text):
    """Splits at commas, dropping the white space around the parts."""
    return [part.strip() for part in text.split(",")]
