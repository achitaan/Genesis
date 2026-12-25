"""Records: their types, their data and their canonical form and order."""

import re
from collections import namedtuple

import names

TYPES = ["SOA", "NS", "MX", "A", "TXT", "CNAME"]  # in canonical order
TARGET_TYPES = ("NS", "MX", "CNAME")
MAX_TIME = 2147483647
MAX_SERIAL = 4294967295
MAX_STRING = 255
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


class Record(namedtuple("Record", "owner ttl type data")):
    """data is the data as written in canonical form."""

    __slots__ = ()

    def __str__(self):
        return "%s %d %s %s" % self

    @property
    def target(self):
        """The name that an NS, MX or CNAME record points to, otherwise None."""
        return self.data.split(" ")[-1] if self.type in TARGET_TYPES else None

    def with_target(self, target):
        number = self.data.split(" ")[:-1]
        return self._replace(data=" ".join(number + [target]))

    def sort_key(self):
        if self.type == "MX":
            number, name = self.data.split(" ")
            data = [int(number), name]
        elif self.type == "A":
            data = [int(part) for part in self.data.split(".")]
        else:
            data = [self.data]
        return names.sort_key(self.owner), TYPES.index(self.type), data


def canonical(records):
    return sorted(records, key=Record.sort_key)


# Parse functions; all raise ValueError for wrong input.

def parse_type(text):
    if text.upper() not in TYPES:
        raise ValueError(text)
    return text.upper()


def parse_time(text):
    if re.fullmatch("[0-9]+", text):
        seconds = int(text)
    elif re.fullmatch("([0-9]+[smhdw])+", text):
        seconds = sum(int(number) * UNITS[unit]
                      for number, unit in re.findall("([0-9]+)([smhdw])", text))
    else:
        raise ValueError(text)
    if seconds > MAX_TIME:
        raise ValueError(text)
    return seconds


def parse_data(record_type, fields, origin):
    """The canonical data of a record from its fields."""
    if record_type == "TXT":
        if not fields or any(len(field.text) > MAX_STRING for field in fields):
            raise ValueError("TXT")
        return " ".join('"%s"' % field.text for field in fields)
    parsers = _DATA_FORMS[record_type]
    if len(fields) != len(parsers):
        raise ValueError("wrong number of fields")
    return " ".join(str(parse(plain(field), origin)) for parse, field in zip(parsers, fields))


def plain(field):
    """The text of a field that must not be a quoted string."""
    if field.quoted:
        raise ValueError(field.text)
    return field.text


def _number(limit):
    def parse(text, _origin):
        if not re.fullmatch("[0-9]+", text) or int(text) > limit:
            raise ValueError(text)
        return int(text)
    return parse


def _time(text, _origin):
    return parse_time(text)


def _address(text, _origin):
    parts = text.split(".")
    if len(parts) != 4 or not all(re.fullmatch("0|[1-9][0-9]{0,2}", part) and int(part) <= 255
                                  for part in parts):
        raise ValueError(text)
    return text


_DATA_FORMS = {
    "SOA": [names.parse_name, names.parse_name, _number(MAX_SERIAL)] + [_time] * 4,
    "NS": [names.parse_name],
    "MX": [_number(65535), names.parse_name],
    "A": [_address],
    "CNAME": [names.parse_name],
}
