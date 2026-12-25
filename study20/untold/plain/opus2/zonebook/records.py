"""Records: their types, data, canonical form and order."""
import re
from typing import NamedTuple

from errors import SyntaxFault
from fields import plain_texts
from names import name_key, parse_name

TYPES = ["SOA", "NS", "MX", "A", "TXT", "CNAME"]        # in canonical order
TARGET_TYPES = ("NS", "MX", "CNAME")
MAX_TIME = 2 ** 31 - 1
MAX_SERIAL = 2 ** 32 - 1
MAX_TEXT = 255
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


class Record(NamedTuple):
    owner: str
    ttl: int
    type: str
    data: str                   # in canonical form

    def __str__(self):
        return f"{self.owner} {self.ttl} {self.type} {self.data}"

    @property
    def target(self):
        """The name an NS, MX or CNAME record points to."""
        return self.data.split(" ")[-1]


def record_key(record):
    """The sort key of the canonical order."""
    if record.type == "MX":
        number, name = record.data.split(" ")
        data = (int(number), name)
    elif record.type == "A":
        data = tuple(map(int, record.data.split(".")))
    else:
        data = record.data
    return name_key(record.owner), TYPES.index(record.type), data


def parse_type(text):
    if text.upper() not in TYPES:
        raise SyntaxFault(f"unknown type {text!r}")
    return text.upper()


def parse_number(text, most):
    if not re.fullmatch(r"[0-9]+", text) or int(text) > most:
        raise SyntaxFault(f"wrong number {text!r}")
    return int(text)


def parse_time(text):
    """A TIME or TTL in seconds."""
    if re.fullmatch(r"(?:[0-9]+[smhdw])+", text):
        text = str(sum(int(number) * UNITS[unit]
                       for number, unit in re.findall(r"([0-9]+)([smhdw])", text)))
    return parse_number(text, MAX_TIME)


def parse_ttl_and_type(fields):
    """Reads [TTL] TYPE at the start of the fields: (ttl or None, type, the other fields)."""
    ttl = None
    if fields and not fields[0].quoted and fields[0].text[0] in "0123456789":
        ttl = parse_time(fields[0].text)
        fields = fields[1:]
    if not fields:
        raise SyntaxFault("the type is missing")
    return ttl, parse_type(plain_texts(fields[:1])[0]), fields[1:]


def parse_data(record_type, fields, origin):
    """The canonical form of the DATA fields."""
    if record_type == "TXT":
        if not fields or any(len(field.text) > MAX_TEXT for field in fields):
            raise SyntaxFault("wrong text")
        return " ".join(f'"{field.text}"' for field in fields)
    parsers = _DATA_PARSERS[record_type]
    texts = plain_texts(fields)
    if len(texts) != len(parsers):
        raise SyntaxFault("wrong number of fields")
    return " ".join(str(parser(text, origin)) for parser, text in zip(parsers, texts))


def _address(text, _):
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,2})(?:\.(?:0|[1-9][0-9]{0,2})){3}", text):
        raise SyntaxFault(f"wrong address {text!r}")
    if any(int(number) > 255 for number in text.split(".")):
        raise SyntaxFault(f"wrong address {text!r}")
    return text


def _time(text, _):
    return parse_time(text)


_DATA_PARSERS = {
    "NS": [parse_name],
    "CNAME": [parse_name],
    "MX": [lambda text, _: parse_number(text, 65535), parse_name],
    "A": [_address],
    "SOA": [parse_name, parse_name, lambda text, _: parse_number(text, MAX_SERIAL)] + [_time] * 4,
}
