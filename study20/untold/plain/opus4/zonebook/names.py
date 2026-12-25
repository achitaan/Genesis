"""Domain names. Inside the program they are lower case with a final dot."""
import re

from errors import require

LABEL = re.compile(r"[a-z0-9_-]{1,63}")
MAX_LENGTH = 253


def complete_name(text, origin, wildcard=False):
    """The complete name for a name as written; raises FormError.

    With wildcard its first label may be *.
    """
    if text == "@":
        return origin
    name = text.lower()
    if not name.endswith("."):
        name += "." + origin
    labels = name[:-1].split(".")
    if wildcard and labels[0] == "*":
        labels = labels[1:]
    require(labels and all(LABEL.fullmatch(label) for label in labels))
    require(len(name) - 1 <= MAX_LENGTH)
    return name


def is_within(name, top):
    """Is the name equal to top or below it?"""
    return name == top or name.endswith("." + top)


def parent(name):
    return name.partition(".")[2]


def name_order(name):
    """Sort key: label by label from the right."""
    return name[:-1].split(".")[::-1]
