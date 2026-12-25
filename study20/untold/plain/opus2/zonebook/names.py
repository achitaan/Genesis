"""Domain names. In the program they are complete, in lower case and with the final dot."""
import re

from errors import SyntaxFault

LABEL = re.compile(r"[a-z0-9_-]{1,63}")
MAX_LENGTH = 253


def parse_name(text, origin, wildcard=False):
    """The complete name; wildcard tells whether * is allowed as the first label."""
    if text == "@":
        return origin
    name = text.lower()
    if not name.endswith("."):
        name += "." + origin
    labels = name[:-1].split(".")
    if wildcard and labels[0] == "*":
        labels = labels[1:]
    if len(name) - 1 > MAX_LENGTH or not all(LABEL.fullmatch(label) for label in labels):
        raise SyntaxFault(f"wrong name {text!r}")
    return name


def is_within(name, top):
    """Whether a name is equal to or below another one."""
    return name == top or name.endswith("." + top)


def parent(name):
    return name.partition(".")[2]


def name_key(name):
    """The sort key of names: label by label from the right."""
    return name[:-1].split(".")[::-1]
