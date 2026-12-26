"""Changes files: reading them, and carrying out their operations.

parse_changes makes a list of operations. Each has the line and the zone it is
for, and a method apply(draft), which raises Refused if it is not possible.
"""
from errors import FormError, InputError, require
from lexer import plain_text, split_entries
from names import complete_name, is_within
from records import Record, parse_data, parse_type, take_ttl


class Refused(Exception):
    """An operation that is not possible."""


class Draft:
    """The records of a zone while it is being changed."""

    def __init__(self, zone):
        self.zone = zone
        self.records = {record.key: record for record in zone.records}

    def of(self, owner, kind=None):
        return [record for record in self.records.values()
                if record.owner == owner and kind in (None, record.type)]


class Operation:
    def __init__(self, line, zone_name):
        self.line = line
        self.zone_name = zone_name


class SelectZone(Operation):
    def apply(self, draft):
        if draft.zone.soa is None:
            raise Refused()


class Add(Operation):
    def __init__(self, line, zone_name, fields):
        super().__init__(line, zone_name)
        self.owner = _owner(fields[0], zone_name, wildcard=True)
        self.ttl, rest = take_ttl(fields[1:])
        self.type, self.data = _type_and_data(rest, zone_name)
        require(self.data is not None)

    def apply(self, draft):
        ttl = self.ttl
        if ttl is None:
            ttl = min((record.ttl for record in draft.of(self.owner, self.type)),
                      default=draft.zone.soa.ttl)
        record = Record(self.owner, ttl, self.type, self.data)
        if record.key in draft.records:
            raise Refused()
        draft.records[record.key] = record


class Remove(Operation):
    def __init__(self, line, zone_name, fields):
        super().__init__(line, zone_name)
        self.owner = _owner(fields[0], zone_name, wildcard=True)
        self.type, self.data = _type_and_data(fields[1:], zone_name)

    def apply(self, draft):
        found = [record for record in draft.of(self.owner, self.type)
                 if self.data in (None, record.fields)]
        if not found:
            raise Refused()
        for record in found:
            del draft.records[record.key]


class Rename(Operation):
    def __init__(self, line, zone_name, fields):
        super().__init__(line, zone_name)
        require(len(fields) == 2)
        self.old, self.new = (_owner(field, zone_name) for field in fields)

    def apply(self, draft):
        if (self.old == draft.zone.apex or not draft.of(self.old)
                or draft.of(self.new)):
            raise Refused()
        renamed = {}
        for record in draft.records.values():
            if record.owner == self.old:
                record = record._replace(owner=self.new)
            if record.target == self.old:
                record = record.with_target(self.new)
            other = renamed.get(record.key)
            if other is None or record.ttl < other.ttl:
                renamed[record.key] = record
        draft.records = renamed


OPERATIONS = {"add": Add, "remove": Remove, "rename": Rename}


def _owner(field, zone_name, wildcard=False):
    apex = zone_name + "."
    name = complete_name(plain_text(field), apex, wildcard)
    require(is_within(name, apex))
    return name


def _type_and_data(fields, zone_name):
    """The type, and the data or None if there are no fields for it."""
    require(fields)
    kind = parse_type(plain_text(fields[0]))
    require(kind != "SOA")
    if len(fields) == 1:
        return kind, None
    return kind, parse_data(kind, fields[1:], zone_name + ".")


def parse_changes(text, zone_names):
    """The operations in the text; raises InputError if it is malformed."""
    operations = []
    zone_name = None
    try:
        for entry in split_entries(text, allow_brackets=False):
            word = plain_text(entry.fields[0])
            args = entry.fields[1:]
            require(args)
            if word == "zone":
                zone_name = plain_text(args[0])
                require(len(args) == 1 and zone_name in zone_names)
                operations.append(SelectZone(entry.line, zone_name))
            else:
                require(word in OPERATIONS and zone_name is not None)
                operations.append(OPERATIONS[word](entry.line, zone_name, args))
    except FormError:
        raise InputError()
    return operations
