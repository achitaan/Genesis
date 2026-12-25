"""The CHANGES file of apply and its operations."""
import collections

import lexer
import names
import records
from checker import soa_is_right
from errors import Invalid, UsageError

# name is the NAME or OLD; new is the NEW of rename.  data is None for a
# remove without DATA.
Operation = collections.namedtuple("Operation", "line word zone name ttl type data new")


class Refused(Exception):
    def __init__(self, line):
        super().__init__(line)
        self.line = line


def fields_of(line):
    fields = list(lexer.scan(line))
    if "(" in fields or ")" in fields:
        raise Invalid("parentheses")
    return fields


def parse_operation(number, fields, zone, zones):
    word, args = fields[0], fields[1:]
    if word.quoted or word.text not in ("zone", "add", "remove", "rename"):
        raise Invalid("unknown operation")
    word = word.text

    def plain(index):
        if index >= len(args) or args[index].quoted:
            raise Invalid("missing or quoted field")
        return args[index].text

    def operation(name=None, ttl=None, kind=None, data=None, new=None):
        return Operation(number, word, zone, name, ttl, kind, data, new)

    if word == "zone":
        zone = plain(0)
        if len(args) != 1 or zone not in zones:
            raise Invalid("no such zone")
        return operation()
    if zone is None:
        raise Invalid("no zone line yet")
    apex = zone + "."

    def name_at(index, wildcard):
        name = names.resolve(plain(index), apex, wildcard)
        if not names.at_or_below(name, apex):
            raise Invalid("not in the zone")
        return name

    if word == "rename":
        if len(args) != 2:
            raise Invalid("wrong number of fields")
        return operation(name_at(0, False), new=name_at(1, False))
    name = name_at(0, True)
    at, ttl = 1, None
    if word == "add" and len(args) > 1 and args[1].text[:1].isdigit():
        ttl = names.time(plain(1))
        at = 2
    if at >= len(args):
        raise Invalid("no type")
    kind = records.parse_type(args[at])
    if kind == "SOA":
        raise Invalid("SOA cannot be changed")
    rest = args[at + 1:]
    data = None
    if word == "add" or rest:
        data = records.parse_data(kind, rest, apex)
    return operation(name, ttl, kind, data)


def parse(text, zones):
    operations = []
    zone = None
    for number, line in enumerate(lexer.lines_of(text), 1):
        try:
            fields = fields_of(line)
            if not fields:
                continue
            operation = parse_operation(number, fields, zone, zones)
        except Invalid:
            raise UsageError("CHANGES line %d is malformed" % number)
        if operation.word == "zone":
            zone = fields[1].text
            operation = operation._replace(zone=zone)
        operations.append(operation)
    return operations


def add(state, op):
    if (op.name, op.type, op.data) in state:
        raise Refused(op.line)
    ttl = op.ttl
    if ttl is None:
        same = [r.ttl for r in state.values() if r.owner == op.name and r.type == op.type]
        if same:
            ttl = min(same)
        else:
            ttl = next(r.ttl for r in state.values() if r.type == "SOA")
    record = records.Record(op.name, ttl, op.type, op.data)
    state[records.key(record)] = record


def remove(state, op):
    gone = [k for k in state
            if k[0] == op.name and k[1] == op.type and (op.data is None or k[2] == op.data)]
    if not gone:
        raise Refused(op.line)
    for k in gone:
        del state[k]


def rename(state, op):
    owners = {r.owner for r in state.values()}
    if op.name == op.zone + "." or op.name not in owners or op.new in owners:
        raise Refused(op.line)
    renamed = {}
    for record in state.values():
        if record.owner == op.name:
            record = record._replace(owner=op.new)
        if records.target(record) == op.name:
            record = record._replace(data=record.data[:-1] + (op.new,))
        k = records.key(record)
        if k not in renamed or record.ttl < renamed[k].ttl:
            renamed[k] = record
    state.clear()
    state.update(renamed)


def carry_out(operations, zones):
    """The new records of the zones; raises Refused."""
    states = {zone: {records.key(r): r for r in found} for zone, found in zones.items()}
    for op in operations:
        state = states[op.zone]
        if op.word == "zone":
            if not soa_is_right(op.zone, list(state.values())):
                raise Refused(op.line)
        else:
            {"add": add, "remove": remove, "rename": rename}[op.word](state, op)
    return {zone: list(state.values()) for zone, state in states.items()}
