"""Domain names and times.  Names are lower case and end with a dot."""
import re

from errors import Invalid

LABEL = re.compile(r"[A-Za-z0-9_-]{1,63}\Z")
DIGITS = re.compile(r"[0-9]+\Z")
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
MAX_TIME = 2147483647


def number(text, maximum):
    if not DIGITS.match(text) or len(text.lstrip("0")) > 10 or int(text) > maximum:
        raise Invalid("bad number")
    return int(text)


def time(text):
    """A TIME or TTL in seconds."""
    if DIGITS.match(text):
        return number(text, MAX_TIME)
    if not re.match(r"(?:[0-9]+[smhdw])+\Z", text):
        raise Invalid("bad time")
    total = sum(number(digits, MAX_TIME) * UNITS[unit]
                for digits, unit in re.findall(r"([0-9]+)([smhdw])", text))
    if total > MAX_TIME:
        raise Invalid("time too large")
    return total


def complete(text, wildcard=False):
    """Checks a name that ends with a dot and returns it in lower case."""
    if not text.endswith(".") or len(text) > 254:
        raise Invalid("bad name")
    labels = text[:-1].split(".")
    for index, label in enumerate(labels):
        if wildcard and index == 0 and label == "*":
            continue
        if not LABEL.match(label):
            raise Invalid("bad label")
    return text.lower()


def resolve(text, origin, wildcard=False):
    """The full name for a name written relative to origin."""
    if text == "@":
        return origin
    if not text.endswith("."):
        text = text + "." + origin
    return complete(text, wildcard)


def at_or_below(name, top):
    return name == top or name.endswith("." + top)


def parent(name):
    return name.split(".", 1)[1]


def order_key(name):
    return name[:-1].split(".")[::-1]
