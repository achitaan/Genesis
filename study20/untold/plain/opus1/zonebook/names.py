"""Domain names. Inside the program they are complete, in lower case and end
with a dot. Parse functions raise ValueError for a wrong name."""

import re

LABEL = re.compile(r"[a-z0-9_-]{1,63}")
MAX_LENGTH = 253


def parse_complete(text, wildcard=False):
    """A name with a final dot; with wildcard its first label may be *."""
    name = text.lower()
    if not name.endswith(".") or len(name) - 1 > MAX_LENGTH:
        raise ValueError(text)
    labels = name[:-1].split(".")
    if wildcard and labels[0] == "*" and len(labels) > 1:
        del labels[0]
    if not all(LABEL.fullmatch(label) for label in labels):
        raise ValueError(text)
    return name


def parse_name(text, origin, wildcard=False):
    """A name as written in a file, where it may be relative to the origin."""
    if text == "@":
        text = origin
    elif not text.endswith("."):
        text = text + "." + origin
    return parse_complete(text, wildcard)


def parse_owner(text, origin, apex, wildcard=True):
    """A name that must be the apex of a zone or below it."""
    name = parse_name(text, origin, wildcard)
    if name != apex and not is_below(name, apex):
        raise ValueError(text)
    return name


def is_below(name, other):
    return name.endswith("." + other)


def parent(name):
    """The name one label shorter; empty at the top."""
    return name.partition(".")[2]


def sort_key(name):
    return name.split(".")[::-1]
