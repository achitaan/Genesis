"""Records: their types, their data and the canonical form."""
import re
from collections import namedtuple

from errors import require
from lexer import plain_text
from names import complete_name, name_order

TYPES = ["SOA", "NS", "MX", "A", "TXT", "CNAME"]  # in canonical order
TARGET_TYPES = ("NS", "MX", "CNAME")
MAX_TIME = 2147483647
MAX_SERIAL = 4294967295
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


class Record(namedtuple("Record", "owner ttl type fields")):
    """fields are the parts of the data, as written in canonical form."""

    @property
    def data(self):
        return " ".join(self.fields)

    @property
    def key(self):
        """Equal for equal records, whatever their TTL."""
        return self.owner, self.type, self.fields

    @property
    def target(self):
        """The name that an NS, MX or CNAME record points to."""
        return self.fields[-1] if self.type in TARGET_TYPES else None

    def with_target(self, name):
        return self._replace(fields=self.fields[:-1] + (name,))

    def __str__(self):
        return "%s %d %s %s" % (self.owner, self.ttl, self.type, self.data)


def canonical_order(record):
    """Sort key for records."""
    data = (record.data,)
    if record.type == "MX":
        data = (int(record.fields[0]), record.fields[1])
    elif record.type == "A":
        data = tuple(map(int, record.data.split(".")))
    return name_order(record.owner), TYPES.index(record.type), data


# ---------------------------------------------------------------- parsing

def parse_type(text):
    require(text.upper() in TYPES)
    return text.upper()


def parse_number(text, highest):
    require(re.fullmatch(r"[0-9]+", text))
    require(int(text) <= highest)
    return int(text)


def parse_time(text):
    if re.fullmatch(r"[0-9]+", text):
        seconds = int(text)
    else:
        require(re.fullmatch(r"([0-9]+[smhdw])+", text))
        seconds = sum(int(digits) * UNITS[unit]
                      for digits, unit in re.findall(r"([0-9]+)([smhdw])", text))
    require(seconds <= MAX_TIME)
    return seconds


def take_ttl(fields):
    """Split fields into the TTL, None if there is none, and the rest."""
    if fields and fields[0].plain and fields[0].text[0] in "0123456789":
        return parse_time(fields[0].text), fields[1:]
    return None, fields


def parse_data(kind, fields, origin):
    """The data of a record in canonical form, as a tuple of strings."""
    require(fields)
    if kind == "TXT":
        require(all(len(field.text) <= 255 for field in fields))
        return tuple('"%s"' % field.text for field in fields)
    texts = [plain_text(field) for field in fields]
    parsers = DATA_PARSERS[kind]
    require(len(texts) == len(parsers))
    return tuple(parse(text, origin) for parse, text in zip(parsers, texts))


def _address(text, _):
    numbers = text.split(".")
    require(len(numbers) == 4)
    for number in numbers:
        require(re.fullmatch(r"0|[1-9][0-9]{0,2}", number) and int(number) <= 255)
    return text


def _preference(text, _):
    return str(parse_number(text, 65535))


def _serial(text, _):
    return str(parse_number(text, MAX_SERIAL))


def _time(text, _):
    return str(parse_time(text))


DATA_PARSERS = {
    "NS": [complete_name],
    "CNAME": [complete_name],
    "MX": [_preference, complete_name],
    "A": [_address],
    "SOA": [complete_name, complete_name, _serial, _time, _time, _time, _time],
}
