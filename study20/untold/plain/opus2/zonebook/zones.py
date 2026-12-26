"""Zones and the folder they are kept in."""
import os

from errors import InputError, SyntaxFault
from fields import plain_texts, split_entries
from names import is_within, parse_name
from records import (MAX_SERIAL, Record, parse_data, parse_time, parse_ttl_and_type, record_key)

FOLDER = "zones"
ENDING = ".zone"
ENCODING = {"encoding": "utf-8", "errors": "surrogateescape"}


def read_text(path):
    with open(path, **ENCODING) as file:
        return file.read()


class Zone:
    """The records of a zone. No two are equal in owner, type and data."""

    def __init__(self, name):
        self.name = name
        self.apex = name + "."
        self._owners = {}       # owner -> {(type, data): ttl}

    @classmethod
    def parse(cls, name, text):
        """Raises SyntaxFault with the line number of the first faulty entry."""
        zone = cls(name)
        origin, default_ttl, owner = zone.apex, None, None
        for entry in split_entries(text):
            fields = entry.fields
            try:
                if entry.first_character == "$":
                    word, value = _directive(fields)
                    if word == "$TTL":
                        default_ttl = parse_time(value)
                    elif value.endswith("."):
                        origin = parse_name(value, origin)
                    else:
                        raise SyntaxFault("the origin is not complete")
                    continue
                if entry.first_character not in " \t":
                    owner = zone.parse_owner(fields[0], origin)
                    fields = fields[1:]
                elif owner is None:
                    raise SyntaxFault("there is no record before")
                ttl, record_type, fields = parse_ttl_and_type(fields)
                if ttl is None:
                    ttl = default_ttl
                if ttl is None:
                    raise SyntaxFault("there is no TTL")
                record = Record(owner, ttl, record_type, parse_data(record_type, fields, origin))
            except SyntaxFault:
                raise SyntaxFault(entry.line) from None
            if zone.ttl_of(record) is None:
                zone.put(record)
        return zone

    def parse_owner(self, field, origin, wildcard=True):
        """The name in a field, which must be in this zone."""
        owner = parse_name(plain_texts([field])[0], origin, wildcard)
        if not is_within(owner, self.apex):
            raise SyntaxFault(f"{owner} is not in the zone")
        return owner

    def owners(self):
        return self._owners.keys()

    def records_of(self, owner, record_type=None):
        """The records of an owner in canonical order, if wanted only those of one type."""
        return sorted((Record(owner, ttl, kind, data)
                       for (kind, data), ttl in self._owners.get(owner, {}).items()
                       if record_type in (None, kind)), key=record_key)

    def records(self):
        """All records in canonical order."""
        return sorted((Record(owner, ttl, kind, data)
                       for owner, entries in self._owners.items()
                       for (kind, data), ttl in entries.items()), key=record_key)

    def ttl_of(self, record):
        """The TTL of the record equal in owner, type and data, None if there is none."""
        return self._owners.get(record.owner, {}).get((record.type, record.data))

    def put(self, record):
        """Adds a record or replaces the TTL of the one equal to it."""
        self._owners.setdefault(record.owner, {})[record.type, record.data] = record.ttl

    def delete(self, record):
        entries = self._owners[record.owner]
        del entries[record.type, record.data]
        if not entries:
            del self._owners[record.owner]

    def soa(self):
        """The SOA record if there is exactly one and it is at the apex, else None."""
        found = [record for owner in self._owners for record in self.records_of(owner, "SOA")]
        return found[0] if len(found) == 1 and found[0].owner == self.apex else None

    def raise_serial(self):
        """Raises the serial by one; returns the old and the new one."""
        soa = self.soa()
        parts = soa.data.split(" ")
        old = int(parts[2])
        new = 0 if old == MAX_SERIAL else old + 1
        parts[2] = str(new)
        self.delete(soa)
        self.put(soa._replace(data=" ".join(parts)))
        return old, new

    def save(self):
        with open(zone_path(self.name), "w", **ENCODING) as file:
            file.writelines(f"{record}\n" for record in self.records())


def _directive(fields):
    texts = plain_texts(fields)
    if len(texts) != 2 or texts[0] not in ("$ORIGIN", "$TTL"):
        raise SyntaxFault("wrong directive")
    return texts


def zone_path(name):
    return os.path.join(FOLDER, name + ENDING)


def load_zones():
    """All zones as ({name: Zone}, {name of an unreadable zone: line})."""
    try:
        files = os.listdir(FOLDER)
    except OSError as error:
        raise InputError(str(error)) from None
    zones, unreadable = {}, {}
    for name in sorted(file.removesuffix(ENDING) for file in files if file.endswith(ENDING)):
        try:
            zones[name] = Zone.parse(name, read_text(zone_path(name)))
        except SyntaxFault as fault:
            unreadable[name] = fault.args[0]
    return zones, unreadable
