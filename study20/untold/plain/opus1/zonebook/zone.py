"""A zone: its records, and reading them from the text of a zone file."""

from errors import Unreadable
from lexer import read_entries
from names import parent, parse_complete, parse_owner
from records import MAX_SERIAL, Record, canonical, parse_data, parse_time, parse_type, plain


class Zone:
    """Records are unique in owner, type and data. A zone is not changed; use
    with_records for a new state."""

    def __init__(self, name, records):
        self.name = name
        self.apex = name + "."
        self.records = records
        self.by_owner = {}
        for record in records:
            self.by_owner.setdefault(record.owner, []).append(record)
        # Names that own records or have a name below them that does.
        self.existing = {self.apex}
        for owner in self.by_owner:
            while owner not in self.existing:
                self.existing.add(owner)
                owner = parent(owner)

    def with_records(self, records):
        return Zone(self.name, records)

    def owned(self, name, record_type=None):
        return [record for record in self.by_owner.get(name, [])
                if record_type in (None, record.type)]

    def soa(self):
        """The SOA record, or None unless there is exactly one, at the apex."""
        found = [record for record in self.records if record.type == "SOA"]
        return found[0] if len(found) == 1 and found[0].owner == self.apex else None

    def serial(self):
        return int(self.soa().data.split(" ")[2])

    def with_next_serial(self):
        soa = self.soa()
        data = soa.data.split(" ")
        data[2] = str((self.serial() + 1) % (MAX_SERIAL + 1))
        new = soa._replace(data=" ".join(data))
        return self.with_records([new if record is soa else record for record in self.records])

    def text(self):
        """The zone file in canonical form."""
        return "".join(str(record) + "\n" for record in canonical(self.records))


def parse_zone(name, text):
    """Raises Unreadable for the first entry that breaks the rules."""
    reader = _ZoneReader(name + ".")
    for entry in read_entries(text):
        try:
            reader.read(entry)
        except ValueError:
            raise Unreadable(entry.line)
    return Zone(name, list(reader.records.values()))


class _ZoneReader:
    def __init__(self, apex):
        self.apex = apex
        self.origin = apex
        self.ttl = None
        self.owner = None  # of the last record
        self.records = {}  # (owner, type, data) -> first record of this kind

    def read(self, entry):
        word = entry.fields[0]
        if word.text in ("$ORIGIN", "$TTL") and not word.quoted and not entry.indented:
            if len(entry.fields) != 2:
                raise ValueError("wrong number of fields")
            value = plain(entry.fields[1])
            if word.text == "$ORIGIN":
                self.origin = parse_complete(value)
            else:
                self.ttl = parse_time(value)
        else:
            self.read_record(entry)

    def read_record(self, entry):
        fields = list(entry.fields)
        if not entry.indented:
            self.owner = parse_owner(plain(fields.pop(0)), self.origin, self.apex)
        if self.owner is None:
            raise ValueError("no record before this one")
        ttl, record_type, data = parse_record(fields, self.origin)
        ttl = self.ttl if ttl is None else ttl
        if ttl is None:
            raise ValueError("no TTL")
        self.records.setdefault((self.owner, record_type, data),
                                Record(self.owner, ttl, record_type, data))


def parse_record(fields, origin):
    """Reads [TTL] TYPE DATA... and returns (ttl or None, type, data)."""
    fields = list(fields)
    ttl = None
    if fields and fields[0].text[:1].isdigit():
        ttl = parse_time(plain(fields.pop(0)))
    if not fields:
        raise ValueError("no type")
    record_type = parse_type(plain(fields[0]))
    return ttl, record_type, parse_data(record_type, fields[1:], origin)
