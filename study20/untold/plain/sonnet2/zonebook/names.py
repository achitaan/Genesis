"""Domain names, times and numbers."""
import re

from errors import Invalid

LABEL = re.compile(r"[A-Za-z0-9_-]{1,63}")
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
MAX_TIME = 2147483647


def require(condition):
    if not condition:
        raise Invalid()


def valid_name(name, wildcard=False):
    """name is complete and has its final dot; returns it in lower case."""
    require(name.endswith(".") and len(name) <= 254)
    labels = name[:-1].split(".")
    for position, label in enumerate(labels):
        require(LABEL.fullmatch(label) or (wildcard and position == 0 and label == "*"))
    return name.lower()


def complete(word, origin, wildcard=False):
    """The complete name meant by a word of a file."""
    if word == "@":
        return origin
    if not word.endswith("."):
        word = word + "." + origin
    return valid_name(word, wildcard)


def is_within(name, zone):
    """name is zone or below it; both complete."""
    return name == zone or name.endswith("." + zone)


def parent(name):
    return name.split(".", 1)[1]


def order_key(name):
    return name[:-1].split(".")[::-1]


def number(word, maximum):
    require(re.fullmatch(r"[0-9]+", word))
    digits = word.lstrip("0") or "0"
    require(len(digits) <= len(str(maximum)) and int(digits) <= maximum)
    return int(digits)


def time(word):
    if re.fullmatch(r"[0-9]+", word):
        return number(word, MAX_TIME)
    require(re.fullmatch(r"(?:[0-9]+[smhdw])+", word))
    total = sum(number(value, MAX_TIME) * UNITS[unit]
                for value, unit in re.findall(r"([0-9]+)([smhdw])", word))
    require(total <= MAX_TIME)
    return total
