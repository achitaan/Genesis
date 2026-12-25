"""A zone and its file format."""
from functools import cached_property

from errors import FormError, UnreadableZone, require
from lexer import BadEntry, plain_text, split_entries
from names import complete_name, is_within, parent
from records import (MAX_SERIAL, Record, canonical_order, parse_data, parse_time,
                     parse_type, take_ttl)


class Zone:
    """The records of a zone; they are not changed after it is made."""

    def __init__(self, name, records):
        self.name = name
        self.apex = name + "."
        self.records = sorted(records, key=canonical_order)

    @cached_property
    def by_owner(self):
        table = {}
        for record in self.records:
            table.setdefault(record.owner, []).append(record)
        return table

    @cached_property
    def existing_names(self):
        """All names that own records or have a name below that does."""
        names = {self.apex}
        for name in self.by_owner:
            while name not in names:
                names.add(name)
                name = parent(name)
        return names

    def records_of(self, owner, kind=None):
        return [record for record in self.by_owner.get(owner, [])
                if kind is None or record.type == kind]

    @property
    def soa(self):
        """The SOA record, or None if there is not exactly one, at the apex."""
        found = [record for record in self.records if record.type == "SOA"]
        if len(found) == 1 and found[0].owner == self.apex:
            return found[0]
        return None

    @property
    def serial(self):
        return int(self.soa.fields[2])

    def with_next_serial(self):
        serial = 0 if self.serial == MAX_SERIAL else self.serial + 1
        old = self.soa
        new = old._replace(fields=old.fields[:2] + (str(serial),) + old.fields[3:])
        return Zone(self.name, [new if record is old else record
                                for record in self.records])

    def to_text(self):
        return "".join(str(record) + "\n" for record in self.records)


def parse_zone(name, text):
    """The Zone for the text of its file; raises UnreadableZone."""
    reader = _ZoneReader(name + ".")
    line = None
    try:
        for entry in split_entries(text, allow_brackets=True):
            line = entry.line
            reader.read(entry)
    except BadEntry as error:
        raise UnreadableZone(error.line)
    except FormError:
        raise UnreadableZone(line)
    return Zone(name, reader.records.values())


class _ZoneReader:
    def __init__(self, apex):
        self.apex = apex
        self.origin = apex
        self.ttl = None
        self.owner = None  # of the record before
        self.records = {}  # by key

    def read(self, entry):
        first = entry.fields[0]
        directive = first.text if first.plain and entry.at_margin else None
        if directive == "$ORIGIN":
            text = self._argument(entry)
            require(text.endswith("."))
            self.origin = complete_name(text, self.origin)
        elif directive == "$TTL":
            self.ttl = parse_time(self._argument(entry))
        else:
            self._read_record(entry)

    @staticmethod
    def _argument(entry):
        require(len(entry.fields) == 2)
        return plain_text(entry.fields[1])

    def _read_record(self, entry):
        fields = entry.fields
        if not entry.indented:
            self.owner = complete_name(plain_text(fields[0]), self.origin, wildcard=True)
            require(is_within(self.owner, self.apex))
            fields = fields[1:]
        require(self.owner is not None)
        ttl, fields = take_ttl(fields)
        if ttl is None:
            ttl = self.ttl
        require(ttl is not None and fields)
        kind = parse_type(plain_text(fields[0]))
        record = Record(self.owner, ttl, kind, parse_data(kind, fields[1:], self.origin))
        self.records.setdefault(record.key, record)
