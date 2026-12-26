"""Records: their data, canonical form and order."""
import re
from dataclasses import dataclass, replace

import names
from names import require

TYPES = ["SOA", "NS", "MX", "A", "TXT", "CNAME"]


@dataclass(frozen=True)
class Record:
    owner: str
    ttl: int
    type: str
    data: tuple  # normalised fields

    @property
    def key(self):
        """Records with equal keys are equal, whatever the TTL."""
        return (self.owner, self.type, self.data)

    @property
    def text(self):
        if self.type == "TXT":
            return " ".join('"%s"' % f for f in self.data)
        return " ".join(str(f) for f in self.data)

    @property
    def target(self):
        """The name an NS, MX or CNAME record points to, else None."""
        if self.type in ("NS", "CNAME", "MX"):
            return self.data[-1]
        return None

    def with_owner(self, owner):
        return replace(self, owner=owner)

    def with_target(self, target):
        return replace(self, data=self.data[:-1] + (target,))

    def __str__(self):
        return "%s %d %s %s" % (self.owner, self.ttl, self.type, self.text)


def order(record):
    if record.type == "MX":
        data = (record.data[0], record.data[1])
    elif record.type == "A":
        data = tuple(int(part) for part in record.data[0].split("."))
    else:
        data = record.text
    return (names.order_key(record.owner), TYPES.index(record.type), data, record.ttl)


def parse_type(word):
    require(word.upper() in TYPES)
    return word.upper()


def parse_data(rtype, fields, origin):
    """fields: tokens of the DATA; returns the normalised tuple."""
    if rtype == "TXT":
        require(fields and all(len(f.text) <= 255 for f in fields))
        return tuple(f.text for f in fields)
    require(not any(f.quoted for f in fields))
    words = [f.text for f in fields]
    require(len(words) == {"NS": 1, "CNAME": 1, "MX": 2, "A": 1, "SOA": 7}[rtype])
    if rtype in ("NS", "CNAME"):
        return (names.complete(words[0], origin),)
    if rtype == "MX":
        return (names.number(words[0], 65535), names.complete(words[1], origin))
    if rtype == "A":
        parts = words[0].split(".")
        require(len(parts) == 4)
        require(all(re.fullmatch(r"0|[1-9][0-9]{0,2}", p) and int(p) <= 255 for p in parts))
        return (words[0],)
    return ((names.complete(words[0], origin), names.complete(words[1], origin),
             names.number(words[2], 4294967295))
            + tuple(names.time(w) for w in words[3:]))
