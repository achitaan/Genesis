"""Records: parsing TYPE and DATA, canonical form and order."""
import re
from typing import NamedTuple

import lexer
import names
from errors import Invalid

TYPES = ("SOA", "NS", "MX", "A", "TXT", "CNAME")
WITH_TARGET = ("NS", "MX", "CNAME")
MAX_TTL = 2147483647
MAX_SERIAL = 4294967295
UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


class Record(NamedTuple):
    owner: str
    ttl: int
    type: str
    data: tuple  # canonical strings; for TXT the texts without quotes

    @property
    def key(self):
        """What makes two records equal."""
        return (self.owner, self.type, self.data)

    @property
    def target(self):
        return self.data[-1]

    def data_text(self):
        if self.type == "TXT":
            return " ".join('"%s"' % text for text in self.data)
        return " ".join(self.data)

    def __str__(self):
        return "%s %d %s %s" % (self.owner, self.ttl, self.type, self.data_text())


def order(record):
    if record.type == "MX":
        data = (int(record.data[0]), record.data[1])
    elif record.type == "A":
        data = tuple(int(part) for part in record.data[0].split("."))
    else:
        data = (record.data_text(),)
    return (names.sort_key(record.owner), TYPES.index(record.type), data)


def number(text, maximum):
    if not re.fullmatch(r"[0-9]+", text) or int(text) > maximum:
        raise Invalid("bad number %r" % text)
    return int(text)


def time(text):
    """A TIME or TTL in seconds."""
    if re.fullmatch(r"[0-9]+", text):
        return number(text, MAX_TTL)
    if not re.fullmatch(r"([0-9]+[smhdw])+", text):
        raise Invalid("bad time %r" % text)
    total = sum(int(n) * UNIT_SECONDS[u] for n, u in re.findall(r"([0-9]+)([smhdw])", text))
    if total > MAX_TTL:
        raise Invalid("time too large")
    return total


def type_name(text):
    if text.upper() not in TYPES:
        raise Invalid("unknown type %r" % text)
    return text.upper()


def address(text):
    part = r"(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])"
    if not re.fullmatch(r"(%s\.){3}%s" % (part, part), text):
        raise Invalid("bad address %r" % text)
    return text


def parse_data(kind, fields, origin):
    """The data fields of a record of this type -> canonical tuple."""
    if kind == "TXT":
        if not fields or any(len(f.text) > 255 for f in fields):
            raise Invalid("bad TXT")
        return tuple(f.text for f in fields)
    words = lexer.words(fields)
    if len(words) != {"SOA": 7, "MX": 2}.get(kind, 1):
        raise Invalid("wrong number of data fields")

    def name(text):
        return names.complete(text, origin)

    if kind == "A":
        return (address(words[0]),)
    if kind == "MX":
        return (str(number(words[0], 65535)), name(words[1]))
    if kind == "SOA":
        return ((name(words[0]), name(words[1]), str(number(words[2], MAX_SERIAL)))
                + tuple(str(time(word)) for word in words[3:]))
    return (name(words[0]),)
