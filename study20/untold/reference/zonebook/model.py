"""Names, records and zones."""
import re

TYPES = ["SOA", "NS", "MX", "A", "TXT", "CNAME"]
MAX_TTL = 2147483647
MAX_SERIAL = 4294967295
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
LABEL = re.compile(r"[a-z0-9_-]{1,63}")


class FormError(Exception):
    """Text that does not follow the rules of the zone files."""


def is_below(name, parent):
    return name.endswith("." + parent)


def is_within(name, parent):
    return name == parent or is_below(name, parent)


def parent_of(name):
    return name.split(".", 1)[1]


def name_key(name):
    return name.rstrip(".").split(".")[::-1]


def parse_name(text, origin=None, wildcard=False):
    """The complete name in lower case; without an origin, text must be complete."""
    name = text.lower()
    if origin is not None:
        if name == "@":
            name = origin
        elif not name.endswith("."):
            name = name + "." + origin
    if not name.endswith(".") or len(name) > 254:
        raise FormError("bad name " + text)
    labels = name[:-1].split(".")
    if wildcard and labels[0] == "*" and len(labels) > 1:
        labels = labels[1:]
    if not all(LABEL.fullmatch(label) for label in labels):
        raise FormError("bad name " + text)
    return name


def parse_number(text, limit):
    if not re.fullmatch(r"[0-9]+", text) or int(text) > limit:
        raise FormError("bad number " + text)
    return int(text)


def parse_time(text):
    if re.fullmatch(r"([0-9]+[smhdw])+", text):
        seconds = sum(int(number) * UNITS[unit]
                      for number, unit in re.findall(r"([0-9]+)([smhdw])", text))
        text = str(seconds)
    return parse_number(text, MAX_TTL)


def parse_type(text):
    if text.upper() not in TYPES:
        raise FormError("bad type " + text)
    return text.upper()


class Record:
    """One record. `values` holds the parsed fields of its data."""

    def __init__(self, owner, ttl, type_, values):
        self.owner = owner
        self.ttl = ttl
        self.type = type_
        self.values = tuple(values)

    @property
    def data(self):
        if self.type == "TXT":
            return " ".join('"%s"' % value for value in self.values)
        if self.type == "A":
            return ".".join(str(value) for value in self.values)
        return " ".join(str(value) for value in self.values)

    @property
    def target(self):
        """The name that an NS, MX or CNAME record leads to, else None."""
        return self.values[-1] if self.type in ("NS", "MX", "CNAME") else None

    @property
    def identity(self):
        return self.owner, self.type, self.values

    def with_(self, **changes):
        fields = {"owner": self.owner, "ttl": self.ttl, "type_": self.type,
                  "values": self.values}
        fields.update(changes)
        return Record(**fields)

    def sort_key(self):
        numbers = ()
        if self.type == "A":
            numbers = self.values
        elif self.type == "MX":
            numbers = self.values[:1]
        return name_key(self.owner), TYPES.index(self.type), numbers, self.data

    def __str__(self):
        return "%s %d %s %s" % (self.owner, self.ttl, self.type, self.data)


class Zone:
    def __init__(self, name, records=()):
        self.name = name
        self.apex = name + "."
        self.records = {}            # identity -> Record
        for record in records:
            self.add(record)

    def add(self, record):
        """Add the record unless an equal one exists; tell whether it was added."""
        if record.identity in self.records:
            return False
        self.records[record.identity] = record
        return True

    def remove(self, record):
        del self.records[record.identity]

    def copy(self):
        return Zone(self.name, self.records.values())

    def sorted(self):
        return sorted(self.records.values(), key=Record.sort_key)

    def of(self, owner, type_=None):
        """The records of an owner, in canonical order."""
        return sorted((record for record in self.records.values()
                       if record.owner == owner and type_ in (None, record.type)),
                      key=Record.sort_key)

    def exists(self, name):
        return name == self.apex or any(is_within(record.owner, name)
                                        for record in self.records.values())

    def soa(self):
        """The SOA record, or None if there is not exactly one, at the apex."""
        found = [record for record in self.records.values() if record.type == "SOA"]
        if len(found) == 1 and found[0].owner == self.apex:
            return found[0]
        return None

    def raise_serial(self):
        """Count the serial up; return the old and the new one."""
        soa = self.soa()
        old = soa.values[2]
        new = 0 if old == MAX_SERIAL else old + 1
        self.remove(soa)
        self.add(soa.with_(values=soa.values[:2] + (new,) + soa.values[3:]))
        return old, new
