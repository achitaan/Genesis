"""Records, their canonical form and order."""
import collections

import names
from errors import Invalid

TYPES = ("SOA", "NS", "MX", "A", "TXT", "CNAME")

# data is a tuple: (name,) for NS and CNAME, (number, name) for MX, four
# numbers for A, the strings for TXT and seven values for SOA.
Record = collections.namedtuple("Record", "owner ttl type data")


def key(record):
    """What makes two records equal."""
    return (record.owner, record.type, record.data)


def data_text(record):
    if record.type == "A":
        return ".".join(map(str, record.data))
    if record.type == "TXT":
        return " ".join('"%s"' % text for text in record.data)
    return " ".join(map(str, record.data))


def canonical(record):
    return "%s %d %s %s" % (record.owner, record.ttl, record.type, data_text(record))


def sort_key(record):
    if record.type in ("MX", "A"):
        data = record.data  # compared as numbers first
    else:
        data = data_text(record)
    return (names.order_key(record.owner), TYPES.index(record.type), data)


def ordered(found):
    return sorted(found, key=sort_key)


def target(record):
    """The name an NS, MX or CNAME record points to, or None."""
    if record.type in ("NS", "MX", "CNAME"):
        return record.data[-1]
    return None


def parse_type(field):
    kind = field.text.upper()
    if field.quoted or kind not in TYPES:
        raise Invalid("unknown type")
    return kind


def parse_data(kind, fields, origin):
    if kind == "TXT":
        if not fields or any(len(f.text) > 255 for f in fields):
            raise Invalid("bad text")
        return tuple(f.text for f in fields)
    if any(f.quoted for f in fields):
        raise Invalid("unexpected quoted string")
    words = [f.text for f in fields]
    if len(words) != {"NS": 1, "CNAME": 1, "MX": 2, "A": 1, "SOA": 7}[kind]:
        raise Invalid("wrong number of fields")
    if kind in ("NS", "CNAME"):
        return (names.resolve(words[0], origin),)
    if kind == "MX":
        return (names.number(words[0], 65535), names.resolve(words[1], origin))
    if kind == "A":
        parts = words[0].split(".")
        if len(parts) != 4 or any(len(p) > 1 and p.startswith("0") for p in parts):
            raise Invalid("bad address")
        return tuple(names.number(p, 255) for p in parts)
    return ((names.resolve(words[0], origin), names.resolve(words[1], origin),
             names.number(words[2], 4294967295))
            + tuple(names.time(w) for w in words[3:]))
