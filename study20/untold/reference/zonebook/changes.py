"""Prepared changes: the reader of the change files and the operations."""
from model import FormError, Record, is_within, parse_name, parse_type
from zonefile import parse_data, parse_owner, plain_fields, split_record, unquoted


class Refused(Exception):
    """An operation that cannot be carried out; the text goes to stdout."""


class Operation:
    """One line of a change file, bound to its zone."""

    def __init__(self, line, zone_name):
        self.line = line
        self.zone_name = zone_name

    def refuse_if(self, condition):
        if condition:
            raise Refused("line %d: refused" % self.line)


class SelectZone(Operation):
    def carry_out(self, zone):
        self.refuse_if(zone.soa() is None)


class Add(Operation):
    def __init__(self, line, zone_name, fields):
        super().__init__(line, zone_name)
        apex = zone_name + "."
        if len(fields) < 2:
            raise FormError("too few fields")
        self.owner = parse_owner(unquoted(fields[:1])[0], apex, apex)
        self.ttl, self.type, data = split_record(fields[1:])
        self.values = parse_data(check_type(self.type), data, apex)

    def carry_out(self, zone):
        ttl = self.ttl
        if ttl is None:
            ttl = min((record.ttl for record in zone.of(self.owner, self.type)),
                      default=zone.soa().ttl)
        self.refuse_if(not zone.add(Record(self.owner, ttl, self.type, self.values)))


class Remove(Operation):
    def __init__(self, line, zone_name, fields):
        super().__init__(line, zone_name)
        apex = zone_name + "."
        if len(fields) < 2:
            raise FormError("too few fields")
        self.owner = parse_owner(unquoted(fields[:1])[0], apex, apex)
        self.type = check_type(parse_type(unquoted(fields[1:2])[0]))
        self.values = None
        if len(fields) > 2:
            self.values = tuple(parse_data(self.type, fields[2:], apex))

    def carry_out(self, zone):
        found = [record for record in zone.of(self.owner, self.type)
                 if self.values in (None, record.values)]
        self.refuse_if(not found)
        for record in found:
            zone.remove(record)


class Rename(Operation):
    def __init__(self, line, zone_name, fields):
        super().__init__(line, zone_name)
        apex = zone_name + "."
        if len(fields) != 2:
            raise FormError("two names expected")
        self.old, self.new = [parse_name(field, apex) for field in unquoted(fields)]
        if not (is_within(self.old, apex) and is_within(self.new, apex)):
            raise FormError("not in the zone")

    def carry_out(self, zone):
        self.refuse_if(self.old == zone.apex or not zone.of(self.old) or zone.of(self.new))
        renamed = [self.renamed(record) for record in zone.records.values()]
        zone.records.clear()
        for record in sorted(renamed, key=lambda record: record.ttl):
            zone.add(record)

    def renamed(self, record):
        if record.owner == self.old:
            record = record.with_(owner=self.new)
        if record.target == self.old:
            record = record.with_(values=record.values[:-1] + (self.new,))
        return record


OPERATIONS = {"add": Add, "remove": Remove, "rename": Rename}


def check_type(type_):
    if type_ == "SOA":
        raise FormError("the SOA record cannot be changed")
    return type_


def read_changes(text, zone_names):
    """The operations of a change file; FormError if it is malformed."""
    operations = []
    zone_name = None
    for number, line in enumerate(text.split("\n"), 1):
        fields = plain_fields(line)
        if not fields:
            continue
        word, *rest = fields
        unquoted([word])
        if word == "zone":
            if len(rest) != 1 or rest[0].quoted or rest[0] not in zone_names:
                raise FormError("bad zone")
            zone_name = str(rest[0])
            operations.append(SelectZone(number, zone_name))
        elif word in OPERATIONS and zone_name is not None:
            operations.append(OPERATIONS[word](number, zone_name, rest))
        else:
            raise FormError("bad operation " + word)
    return operations


def difference(old, new):
    """The lines of a change block: records gone and new, without the SOA record."""
    before = {str(record) for record in old.sorted() if record.type != "SOA"}
    after = {str(record) for record in new.sorted() if record.type != "SOA"}
    return (["- %s" % record for record in old.sorted()
             if record.type != "SOA" and str(record) not in after]
            + ["+ %s" % record for record in new.sorted()
               if record.type != "SOA" and str(record) not in before])
