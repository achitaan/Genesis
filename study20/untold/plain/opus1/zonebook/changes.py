"""Prepared changes: reading CHANGES and carrying out its operations.

An operation has the number of its line, the name of its zone and a method
apply, which takes the zone and returns it in its new state or raises Refused.
"""

from collections import namedtuple

from errors import Unreadable
from lexer import read_entries
from names import parse_owner
from records import Record, parse_data, parse_type, plain
from zone import parse_record


class Refused(Exception):
    """An operation that cannot be carried out, with the number of its line."""

    def __init__(self, line):
        super().__init__("line %d: refused" % line)


class Select(namedtuple("Select", "line zone")):
    """zone ZONE"""

    def apply(self, zone):
        if zone.soa() is None:
            raise Refused(self.line)
        return zone


class Add(namedtuple("Add", "line zone owner ttl type data")):
    """add NAME [TTL] TYPE DATA..."""

    def apply(self, zone):
        same_type = zone.owned(self.owner, self.type)
        if any(record.data == self.data for record in same_type):
            raise Refused(self.line)
        ttl = self.ttl
        if ttl is None:
            ttl = min((record.ttl for record in same_type), default=zone.soa().ttl)
        return zone.with_records(zone.records + [Record(self.owner, ttl, self.type, self.data)])


class Remove(namedtuple("Remove", "line zone owner type data")):
    """remove NAME TYPE [DATA...]; data is None if there is none"""

    def apply(self, zone):
        kept = [record for record in zone.records
                if record.owner != self.owner or record.type != self.type
                or self.data not in (None, record.data)]
        if len(kept) == len(zone.records):
            raise Refused(self.line)
        return zone.with_records(kept)


class Rename(namedtuple("Rename", "line zone old new")):
    """rename OLD NEW"""

    def apply(self, zone):
        if self.old == zone.apex or not zone.owned(self.old) or zone.owned(self.new):
            raise Refused(self.line)
        records = {}
        for record in zone.records:
            if record.owner == self.old:
                record = record._replace(owner=self.new)
            if record.target == self.old:
                record = record.with_target(self.new)
            key = record.owner, record.type, record.data
            if key not in records or record.ttl < records[key].ttl:
                records[key] = record
        return zone.with_records(list(records.values()))


def parse_changes(text, zone_names):
    """The operations in CHANGES; raises Unreadable if it is malformed."""
    operations = []
    zone = None
    for entry in read_entries(text, brackets=False):
        try:
            operation = _parse_operation(entry, zone, zone_names)
        except ValueError:
            raise Unreadable(entry.line)
        zone = operation.zone
        operations.append(operation)
    return operations


def _parse_operation(entry, zone, zone_names):
    word, args = plain(entry.fields[0]), entry.fields[1:]
    if word == "zone":
        name, = map(plain, args)
        if name not in zone_names:
            raise ValueError("no such zone")
        return Select(entry.line, name)
    if zone is None:
        raise ValueError("no zone yet")
    parsers = {"add": _parse_add, "remove": _parse_remove, "rename": _parse_rename}
    if word not in parsers or len(args) < 2:
        raise ValueError(word)
    return parsers[word](entry.line, zone, zone + ".", args)


def _parse_add(line, zone, apex, args):
    owner = parse_owner(plain(args[0]), apex, apex)
    ttl, record_type, data = parse_record(args[1:], apex)
    _refuse_soa(record_type)
    return Add(line, zone, owner, ttl, record_type, data)


def _parse_remove(line, zone, apex, args):
    owner = parse_owner(plain(args[0]), apex, apex)
    record_type = parse_type(plain(args[1]))
    _refuse_soa(record_type)
    data = parse_data(record_type, args[2:], apex) if args[2:] else None
    return Remove(line, zone, owner, record_type, data)


def _parse_rename(line, zone, apex, args):
    old, new = (parse_owner(plain(field), apex, apex, wildcard=False) for field in args)
    return Rename(line, zone, old, new)


def _refuse_soa(record_type):
    if record_type == "SOA":
        raise ValueError("SOA records cannot be changed")
