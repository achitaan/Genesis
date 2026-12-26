"""Resource records: names, times, types and data, and their canonical form and order.

Names are kept complete, in lower case and with the final dot; data is kept as the text of
the canonical form.
"""

import re
from typing import NamedTuple

from syntax import Malformed

TYPES = ("SOA", "NS", "MX", "A", "TXT", "CNAME")    # in canonical order
MOST_SECONDS = 2147483647
MOST_SERIAL = 4294967295
UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


class Record(NamedTuple):
    owner: str
    ttl: int
    type: str
    data: str

    def __str__(self):
        return f"{self.owner} {self.ttl} {self.type} {self.data}"

    @property
    def target(self):
        """The name that an NS, MX or CNAME record points to, otherwise None."""
        return self.data.split(" ")[-1] if self.type in ("NS", "MX", "CNAME") else None

    def with_target(self, target):
        *number, _ = self.data.split(" ")
        return self._replace(data=" ".join([*number, target]))

    def sort_key(self):
        data = self.data
        if self.type == "MX":
            number, name = data.split(" ")
            data = (int(number), name)
        elif self.type == "A":
            data = tuple(map(int, data.split(".")))
        return owner_key(self.owner), TYPES.index(self.type), data


def owner_key(name):
    """Compares names label by label from the right."""
    return name.rstrip(".").split(".")[::-1]


def is_within(name, apex):
    """Whether the name is the apex or below it."""
    return name == apex or name.endswith("." + apex)


def parse_name(text, origin=None, wildcard=False):
    """Complete a name with the origin; without origin it is complete with or without dot."""
    if origin is not None and text == "@":
        return origin
    if text.endswith("."):
        name = text
    elif origin is None:
        name = text + "."
    else:
        name = f"{text}.{origin}"
    labels = name[:-1].split(".")
    if wildcard and labels[0] == "*":
        labels = labels[1:]
    if len(name) > 254 or not labels or not all(
            re.fullmatch(r"[A-Za-z0-9_-]{1,63}", label) for label in labels):
        raise Malformed(f"not a name: {text}")
    return name.lower()


def parse_type(text):
    if text.upper() not in TYPES:
        raise Malformed(f"not a type: {text}")
    return text.upper()


def parse_time(text):
    if re.fullmatch(r"[0-9]+", text):
        seconds = int(text)
    elif re.fullmatch(r"([0-9]+[smhdw])+", text):
        seconds = sum(int(number) * UNIT_SECONDS[unit]
                      for number, unit in re.findall(r"([0-9]+)([smhdw])", text))
    else:
        raise Malformed(f"not a time: {text}")
    if seconds > MOST_SECONDS:
        raise Malformed(f"too long: {text}")
    return seconds


def _parse_number(text, most):
    if not re.fullmatch(r"[0-9]+", text) or int(text) > most:
        raise Malformed(f"not a number up to {most}: {text}")
    return str(int(text))


def _parse_address(text):
    numbers = text.split(".")
    if len(numbers) != 4 or not all(
            re.fullmatch(r"0|[1-9][0-9]{0,2}", number) and int(number) <= 255
            for number in numbers):
        raise Malformed(f"not an address: {text}")
    return text


def parse_data(type_, fields, origin):
    """The canonical text of the DATA fields of a record."""
    if type_ == "TXT":
        if not fields or any(len(field.text) > 255 for field in fields):
            raise Malformed("wrong text")
        return " ".join(f'"{field.text}"' for field in fields)
    parsers = {
        "NS": ["name"],
        "CNAME": ["name"],
        "MX": ["preference", "name"],
        "A": ["address"],
        "SOA": ["name", "name", "serial", "time", "time", "time", "time"],
    }[type_]
    if len(fields) != len(parsers):
        raise Malformed("wrong number of fields")
    parse = {
        "name": lambda text: parse_name(text, origin),
        "preference": lambda text: _parse_number(text, 65535),
        "serial": lambda text: _parse_number(text, MOST_SERIAL),
        "time": lambda text: str(parse_time(text)),
        "address": _parse_address,
    }
    return " ".join(parse[kind](plain(field)) for kind, field in zip(parsers, fields))


def plain(field):
    """The text of a field that must not be quoted."""
    if field.quoted:
        raise Malformed("a quoted string is not allowed here")
    return field.text


def parse_ttl_type_data(fields, origin):
    """Parse [TTL] TYPE DATA...; return the TTL (None if missing), type and data."""
    ttl = None
    if fields and plain(fields[0])[0].isdigit():
        ttl = parse_time(fields[0].text)
        fields = fields[1:]
    if not fields:
        raise Malformed("no type")
    type_ = parse_type(plain(fields[0]))
    return ttl, type_, parse_data(type_, fields[1:], origin)
