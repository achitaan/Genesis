"""Prepared changes: reading them and carrying them out on copies of the zones."""

from typing import NamedTuple, Optional

from records import (MOST_SERIAL, Record, is_within, parse_data, parse_name,
                     parse_ttl_type_data, parse_type, plain)
from syntax import Malformed, read_entries
from zone import Zone


class Refused(Exception):
    """An operation cannot be carried out."""

    def __init__(self, line):
        super().__init__(f"line {line}: refused")


# Each operation has a method carry_out, which changes the zone and returns True, or returns
# False if the operation is refused.


class SelectZone(NamedTuple):
    def carry_out(self, zone):
        return zone.soa() is not None


class Add(NamedTuple):
    owner: str
    ttl: Optional[int]
    type: str
    data: str

    def carry_out(self, zone):
        ttl = self.ttl
        if ttl is None:
            present = zone.owned_by(self.owner, self.type) or [zone.soa()]
            ttl = min(record.ttl for record in present)
        return zone.add(Record(self.owner, ttl, self.type, self.data))


class Remove(NamedTuple):
    owner: str
    type: str
    data: Optional[str]     # None: all records of the type

    def carry_out(self, zone):
        records = [record for record in zone.owned_by(self.owner, self.type)
                   if self.data in (None, record.data)]
        for record in records:
            zone.remove(record)
        return bool(records)


class Rename(NamedTuple):
    old: str
    new: str

    def carry_out(self, zone):
        if self.old == zone.apex or not zone.owned_by(self.old) or zone.owned_by(self.new):
            return False
        renamed = []
        for record in zone.records():
            changed = record
            if changed.owner == self.old:
                changed = changed._replace(owner=self.new)
            if changed.target == self.old:
                changed = changed.with_target(self.new)
            if changed != record:
                zone.remove(record)
                renamed.append(changed)
        for record in renamed:
            self.add_with_lowest_ttl(zone, record)
        return True

    @staticmethod
    def add_with_lowest_ttl(zone, record):
        if zone.add(record):
            return
        equal = next(other for other in zone.owned_by(record.owner, record.type)
                     if other.data == record.data)
        if record.ttl < equal.ttl:
            zone.remove(equal)
            zone.add(record)


class Step(NamedTuple):
    line: int
    zone_name: str
    operation: object


def parse_changes(text, zone_names):
    """Return the steps of a file of changes; raise Malformed if it is not in order."""
    steps = []
    zone_name = None
    for entry in read_entries(text, brackets=False):
        word, *fields = entry.fields
        word = plain(word)
        if word == "zone":
            if len(fields) != 1 or plain(fields[0]) not in zone_names:
                raise Malformed("no such zone")
            zone_name = fields[0].text
            operation = SelectZone()
        elif zone_name is None or word not in _PARSERS:
            raise Malformed(word)
        else:
            operation = _PARSERS[word](fields, zone_name + ".")
        steps.append(Step(entry.line, zone_name, operation))
    return steps


def _parse_owner(field, apex, wildcard=False):
    name = parse_name(plain(field), apex, wildcard)
    if not is_within(name, apex):
        raise Malformed(f"{name} is not in the zone")
    return name


def _changeable(type_):
    if type_ == "SOA":
        raise Malformed("the SOA record cannot be changed")
    return type_


def _parse_add(fields, apex):
    if not fields:
        raise Malformed("no name")
    owner = _parse_owner(fields[0], apex, wildcard=True)
    ttl, type_, data = parse_ttl_type_data(fields[1:], apex)
    return Add(owner, ttl, _changeable(type_), data)


def _parse_remove(fields, apex):
    if len(fields) < 2:
        raise Malformed("name and type expected")
    owner = _parse_owner(fields[0], apex, wildcard=True)
    type_ = _changeable(parse_type(plain(fields[1])))
    data = parse_data(type_, fields[2:], apex) if len(fields) > 2 else None
    return Remove(owner, type_, data)


def _parse_rename(fields, apex):
    if len(fields) != 2:
        raise Malformed("two names expected")
    return Rename(*(_parse_owner(field, apex) for field in fields))


_PARSERS = {"add": _parse_add, "remove": _parse_remove, "rename": _parse_rename}


def carry_out(steps, zones):
    """Return a new dictionary of zones in which the named ones are changed copies."""
    zones = dict(zones)
    for name in {step.zone_name for step in steps}:
        zones[name] = Zone.with_records(name, zones[name].records())
    for step in steps:
        if not step.operation.carry_out(zones[step.zone_name]):
            raise Refused(step.line)
    return zones


class ZoneChange:
    """The difference between a zone before and after the operations."""

    def __init__(self, before, after):
        self.name = before.name
        old, new = before.records(), after.records()
        self.gone = sorted(set(old) - set(new), key=Record.sort_key)
        self.new = sorted(set(new) - set(old), key=Record.sort_key)
        self.after = after

    def __bool__(self):
        return bool(self.gone or self.new)

    def raise_serial(self):
        """Raise the serial of the new state; return the old and the new serial."""
        soa = self.after.soa()
        primary, contact, serial, *times = soa.data.split(" ")
        next_serial = 0 if int(serial) == MOST_SERIAL else int(serial) + 1
        self.after.remove(soa)
        self.after.add(soa._replace(data=" ".join([primary, contact, str(next_serial), *times])))
        return int(serial), next_serial

    def lines(self):
        return [f"- {record}" for record in self.gone] + [f"+ {record}" for record in self.new]
