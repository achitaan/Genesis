"""A zone: its records, and how they are read from the text of a zone file."""

from records import (Record, is_within, parse_name, parse_time, parse_ttl_type_data, plain)
from syntax import Malformed, UnreadableLine, read_entries


class Zone:
    def __init__(self, name):
        self.name = name
        self.apex = name + "."
        self._owners = {}       # owner -> {(type, data): ttl}
        self._names = None      # see exists()

    @classmethod
    def with_records(cls, name, records):
        zone = cls(name)
        for record in records:
            zone.add(record)
        return zone

    def add(self, record):
        """Add a record unless there is an equal one, whatever its TTL; tell which."""
        owned = self._owners.setdefault(record.owner, {})
        if (record.type, record.data) in owned:
            return False
        owned[record.type, record.data] = record.ttl
        self._names = None
        return True

    def remove(self, record):
        owned = self._owners[record.owner]
        del owned[record.type, record.data]
        if not owned:
            del self._owners[record.owner]
        self._names = None

    def records(self):
        """All records in canonical order."""
        return sorted((record for owner in self._owners for record in self._records_of(owner)),
                      key=Record.sort_key)

    def owned_by(self, owner, type_=None):
        """The records of an owner, perhaps of one type only, in canonical order."""
        return sorted((record for record in self._records_of(owner)
                       if type_ in (None, record.type)), key=Record.sort_key)

    def _records_of(self, owner):
        return [Record(owner, ttl, type_, data)
                for (type_, data), ttl in self._owners.get(owner, {}).items()]

    def exists(self, name):
        """Whether the name is the apex, owns records or has a name below it that does."""
        if self._names is None:
            self._names = {self.apex}
            for owner in self._owners:
                while owner not in self._names:
                    self._names.add(owner)
                    owner = owner.partition(".")[2]
        return name in self._names

    def soa(self):
        """The SOA record, or None if there is not exactly one or it is not at the apex."""
        found = [record for owner in self._owners for record in self.owned_by(owner, "SOA")]
        return found[0] if len(found) == 1 and found[0].owner == self.apex else None


def parse_zone(name, text):
    """Raise UnreadableLine if the text does not follow the rules."""
    zone = Zone(name)
    reader = _Reader(zone)
    for entry in read_entries(text, brackets=True):
        try:
            reader.read(entry)
        except Malformed:
            raise UnreadableLine(entry.line) from None
    return zone


class _Reader:
    """Keeps what the entries of a zone file leave for the ones after them."""

    def __init__(self, zone):
        self.zone = zone
        self.origin = zone.apex
        self.default_ttl = None
        self.owner = None

    def read(self, entry):
        first = entry.fields[0]
        if entry.in_first_column and not first.quoted and first.text in ("$ORIGIN", "$TTL"):
            if len(entry.fields) != 2:
                raise Malformed("one field expected")
            value = plain(entry.fields[1])
            if first.text == "$TTL":
                self.default_ttl = parse_time(value)
            elif value.endswith("."):
                self.origin = parse_name(value)
            else:
                raise Malformed("the origin must be a complete name")
        else:
            self.read_record(entry)

    def read_record(self, entry):
        fields = entry.fields
        if not entry.after_blank:
            self.owner = parse_name(plain(fields[0]), self.origin, wildcard=True)
            fields = fields[1:]
        if self.owner is None or not is_within(self.owner, self.zone.apex):
            raise Malformed("no owner in this zone")
        ttl, type_, data = parse_ttl_type_data(fields, self.origin)
        if ttl is None:
            ttl = self.default_ttl
        if ttl is None:
            raise Malformed("no TTL")
        self.zone.add(Record(self.owner, ttl, type_, data))
