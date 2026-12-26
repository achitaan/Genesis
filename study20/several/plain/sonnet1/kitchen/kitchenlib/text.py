"""Words and names, shared by files and arguments."""
import re

_NAME = re.compile(r"[A-Za-z0-9 '\-]+")
_TAG = re.compile(r"[a-z0-9\-]+")


def normalise(text):
    """Strip the ends and turn every run of spaces and tabs into one space."""
    return re.sub(r"[ \t]+", " ", text.strip())


def is_name(text):
    return _NAME.fullmatch(text) is not None


def is_tag(text):
    return _TAG.fullmatch(text) is not None


def key(name):
    """The form of a name used to compare and sort it."""
    return name.lower()
