"""Domain names, written in lower case with a final dot."""
import re

from errors import Invalid

LABEL = re.compile(r"[A-Za-z0-9_-]{1,63}")


def complete(text, origin, wildcard=False):
    """A name as written -> complete name; wildcard allows * as first label."""
    if text == "@":
        name = origin
    elif text.endswith("."):
        name = text
    else:
        name = text + "." + origin
    labels = name[:-1].split(".")
    for index, label in enumerate(labels):
        if not (LABEL.fullmatch(label) or (wildcard and index == 0 and label == "*")):
            raise Invalid("bad name %r" % text)
    if len(name) - 1 > 253:
        raise Invalid("name too long")
    return name.lower()


def is_within(name, apex):
    """Whether name is apex or below it."""
    return name == apex or name.endswith("." + apex)


def parent(name):
    return name.split(".", 1)[1]


def sort_key(name):
    return tuple(reversed(name[:-1].split(".")))
